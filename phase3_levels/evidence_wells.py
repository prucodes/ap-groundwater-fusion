"""Station construction registers and independent identity checks. Never alter a measured depth."""

import hashlib
import json

import build_nwdp as nw
import numpy as np
import pandas as pd
import shapely
from local_inputs import ALIASES, DATA

OUT = DATA.parent / "source_evidence"
COORD = ["lat", "lon"]
KEY = ["station_code", "station_name", "latitude", "longitude"]
METADATA = KEY + ["well_depth", "well_type", "well_aquifer_type"]


def overlays(d, areas):
    ix, idx = shapely.STRtree(areas).query(
        shapely.points(d.lon, d.lat), predicate="within"
    )
    a = d.iloc[ix].assign(boundary=idx)
    return a[~a.index.duplicated(False)].copy()


def ap_inventory(path, ids, names, areas):
    x = pd.read_csv(path, low_memory=False, encoding="latin1")
    clean, locs, _ = nw.screen(x)
    for i, (name, alias) in ALIASES.items():
        if ids[i]["mandalName"] != name:
            raise ValueError("Geography drift")
        names[i].add(alias)
    m = nw.unique_matches(locs, areas, names)
    meta = x[
        ["Well ID", "Well Depth, m", "Latitude", "Longitude", "Geology", "Agency"]
    ].drop_duplicates()
    meta.columns = ["id", "depth_m", "lat", "lon", "geology", "registry"]
    meta = meta[~meta.id.duplicated(False) & meta.depth_m.between(1.01, 500)]
    water = pd.to_numeric(x["Water Level"], errors="coerce")
    conflicts = set(
        x.loc[water.between(0, 60) & water.gt(x["Well Depth, m"]), "Well ID"]
    )
    meta = meta[~meta.id.isin(conflicts)]
    recent = clean.groupby("id").month.max().rename("last_month")
    return (
        meta.merge(m, on="id", validate="1:1")
        .merge(recent, on="id", validate="1:1")
        .drop(columns="site")
    )


def archive(raw):
    doc = json.loads(raw.read_bytes())
    data = doc["result"]["records"]
    if not doc["success"] or len(data) >= 8000:
        raise ValueError("Partial portal query")
    return data


def stable(rows):
    t = rows[METADATA].drop_duplicates()
    t = t[~t.station_code.duplicated(False)].copy()
    t = t[t.well_depth.between(1.01, 500)]
    t["well_type"] = t.well_type.replace({"None": None, "Not Available": None})
    t["well_aquifer_type"] = t.well_aquifer_type.replace(
        {"None": None, "Not Available": None}
    )
    return t.rename(
        columns={"latitude": "lat", "longitude": "lon", "well_depth": "depth_m"}
    )


def locations(x, name):
    a = x.copy()
    a["y"] = a.lat.round(4)
    a["x"] = a.lon.round(4)
    a["label_id"] = a[name].str.strip().str.casefold()
    return a


def reconcile(tele, reg, overlap):
    """One-to-one pairing on label and coordinates, then overlapping values and depth sanity."""
    r = locations(reg, "station_name")
    t = locations(tele, "label")
    cols = ["label_id", "y", "x"]
    for frame in [r, t]:
        frame["ambiguous"] = frame.duplicated(["y", "x"], keep=False)
    r = r[~r.ambiguous].drop(columns=["ambiguous", "lat", "lon"])
    x = t.merge(r, on=cols, how="left", validate="m:1")
    x = x.merge(overlap, on="station_code", how="left", validate="m:1")
    x["decision"] = np.select(
        [
            x.ambiguous,
            x.station_code.isna(),
            x.test_days.fillna(0).lt(2),
            x.max_gap_m.gt(0.01 + 1e-8),
            x.deepest_m.isna(),
            x.deepest_m.gt(x.depth_m),
        ],
        [
            "ambiguous",
            "unmatched",
            "too_few_days",
            "readings_disagree",
            "no_usable_month",
            "below_bottom",
        ],
        default="supported",
    )
    x["supported_depth_m"] = x.depth_m.where(x.decision.eq("supported"))
    return x.drop(columns=cols + ["ambiguous"])


def compare_days(path, checks, r):
    # Do not reuse the IDP station-code match if labels or coordinates changed within the archive.
    idp = checks.merge(
        r.rename(columns={"lat": "latitude", "lon": "longitude"})[KEY],
        on=KEY,
        validate="m:1",
    )
    idp["time"] = pd.to_datetime(idp.date + " " + idp.time, format="%Y-%m-%d %H:%M:%S")
    idp = locations(
        idp.rename(columns={"latitude": "lat", "longitude": "lon"}), "station_name"
    )
    source = pd.read_csv(
        path, encoding="latin1", usecols=[1, 2, 4, 16, 17, 19, 20], low_memory=False
    )
    source.columns = ["label", "agency", "state", "lat", "lon", "time", "value"]
    if not (source.agency.eq("CGWB") & source.state.eq("Andhra Pradesh")).all():
        raise ValueError("Other state or agency")
    source["time"] = pd.to_datetime(source.time, format="%d-%m-%Y %H:%M")
    source = locations(source.loc[source.time.isin(idp.time)], "label")
    keys = ["time", "y", "x", "label_id"]

    def unique(d, v):
        a = d[
            keys + [v] + (["station_code"] if v == "data_value" else [])
        ].drop_duplicates()
        return a[~a.duplicated(keys, keep=False)]

    p = unique(idp, "data_value").merge(
        unique(source, "value"), on=keys, validate="1:1"
    )
    p = p[
        p.data_value.between(-60, 0, inclusive="neither")
        & p.value.between(-60, 0, inclusive="neither")
    ].copy()
    p["gap"] = (p.data_value - p.value).abs()
    p["day"] = p.time.dt.date
    return (
        p.groupby("station_code")
        .agg(
            test_days=("day", "nunique"),
            pairs=("gap", "size"),
            max_gap_m=("gap", "max"),
        )
        .reset_index()
    )


def subdaily_screen(linked, readings):
    """Conservative hold on a depth link, never remove the outcome or change a reading."""
    keys = ["label", "lat", "lon"]
    candidates = linked.loc[
        linked.decision.eq("supported"), keys + ["station_code", "depth_m"]
    ]
    x = readings.merge(candidates, on=keys, validate="m:1").drop_duplicates()
    x = x.loc[~x.duplicated(["station_code", "time"], keep=False)].copy()
    x["water_m"] = -pd.to_numeric(x.raw, errors="coerce")
    x = x[x.water_m.between(0, 60, inclusive="neither")].copy()
    x["day"] = x.time.dt.floor("D")
    x["excess_m"] = x.water_m - x.depth_m
    x["conflict"] = x.excess_m.gt(1e-8)
    stats = x.groupby("station_code").agg(
        readings=("time", "size"),
        deepest_reading_m=("water_m", "max"),
        conflicting_readings=("conflict", "sum"),
    )
    days = x.groupby(["station_code", "day"])
    stats["conflicting_dates"] = days.conflict.max().groupby(level=0).sum()
    stats["conflicting_daily_medians"] = (
        days.excess_m.median().gt(1e-8).groupby(level=0).sum()
    )
    out = linked.merge(
        stats.reset_index(), on="station_code", how="left", validate="m:1"
    )
    if out.loc[out.decision.eq("supported"), "readings"].isna().any():
        raise ValueError("Missing subdaily history for a supported station")
    hold = out.conflicting_readings.gt(0)
    out.loc[hold, "decision"] = "subdaily_conflict"
    out.loc[hold, "supported_depth_m"] = np.nan
    conflicts = x.loc[
        x.conflict, ["station_code", "label", "time", "water_m", "depth_m", "excess_m"]
    ]
    return out, conflicts.sort_values(["station_code", "time"]).rename(
        columns={"time": "observed_ist"}
    )


def subdaily_archive(path):
    d = pd.read_csv(
        path, encoding="latin1", usecols=[1, 2, 4, 16, 17, 19, 20], low_memory=False
    )
    d.columns = ["label", "agency", "state", "lat", "lon", "time", "raw"]
    if not (d.agency.eq("CGWB") & d.state.eq("Andhra Pradesh")).all():
        raise ValueError("Other state or agency")
    d["time"] = pd.to_datetime(d.time, format="%d-%m-%Y %H:%M")
    return d.drop(columns=["agency", "state"])


def inventory(folder, ids, names, areas, store):
    raw = folder / "manual.csv"
    if (
        hashlib.sha256(raw.read_bytes()).hexdigest()
        != nw.SOURCES["monthly.csv"]["sha256"]
    ):
        raise ValueError("Review state release")
    ap = ap_inventory(raw, ids, names, areas)
    reg = pd.DataFrame(
        [r for i in range(15) for r in archive(folder / f"registry{i * 2000000 + 1}")]
    )
    other = pd.DataFrame(archive(folder / "manualap"))
    if not other.well_depth.eq(1).all():
        raise ValueError("Review changed manual register")
    if not reg.discharge_data_available.eq("No").all():
        raise ValueError("Review newly available discharge information")
    cg = stable(reg[reg.agency_name == "CGWB"])
    check = pd.DataFrame(
        [r for f in sorted(folder.glob("checks*1")) for r in archive(f)]
    )
    history = nw.CACHE / "cg21.csv"
    if (
        hashlib.sha256(history.read_bytes()).hexdigest()
        != "395f1aa236d61a680653cc03148892f7d2e6d46d9989725e66b655829f6957c7"
    ):
        raise ValueError("Check CGWB history hash before publication")
    overlap = compare_days(history, check, cg)
    m = pd.read_csv(DATA / "cg_months.csv.gz")
    cols = ["boundary", "lat", "lon", "label"]
    tele = m[cols].drop_duplicates()
    deepest = m[m.ok].groupby(cols).median_m.max().rename("deepest_m").reset_index()
    tele = tele.merge(deepest, on=cols, how="left", validate="1:1")
    linked = reconcile(tele, cg, overlap)
    readings = pd.concat(
        [subdaily_archive(history), subdaily_archive(folder / "tcg26.csv")],
        ignore_index=True,
    )
    linked, conflicts = subdaily_screen(linked, readings)
    conflicts.to_csv(store / "bottom_conflicts.csv", index=False, float_format="%.6f")
    print("Station matches", linked.decision.value_counts().to_dict())
    # Distinguish supporting inventory locations from the matched telemetry IDs.
    source = pd.DataFrame(archive(folder / "manualcg"))
    manual = overlays(stable(source), areas)
    published = pd.read_csv(
        nw.ROOT / "phase3_levels/cgwb/cgwb_manual_levels.csv",
        dtype={"station_code": str},
    )
    conflict = set(
        published.loc[published.level_mbgl.gt(published.well_depth_m), "station_code"]
    )
    manual = manual[~manual.station_code.isin(conflict)]
    state = overlays(stable(reg[reg.agency_name == "Andhra Pradesh GW"]), areas)
    for label, d in [
        ("cg_registered", manual),
        ("ap_wells", ap),
        ("cg_links", linked),
        ("ap_telemetry", state),
    ]:
        d.sort_values(["boundary", "lat", "lon"]).to_csv(
            store / (label + ".csv"), index=False, float_format="%.8f"
        )
    events = []
    z = pd.read_csv(DATA / "fixed.csv")
    for e in z.loc[z.cgwb_change_m.round(6) >= 2].itertuples():
        months = [f"{e.year}-{mo:02}" for mo in range(5, 9)]
        a = m[
            m.boundary.eq(e.boundary)
            & m.month.isin(months)
            & m.ok
            & m.distance_m.gt(250)
        ]
        sites = (
            a.pivot(index=cols, columns="month", values="median_m")
            .reindex(columns=months)
            .dropna()
            .reset_index()
        )
        if (
            len(sites) != e.sites
            or abs((sites[months[-1]] - sites[months[0]]).median() - e.cgwb_change_m)
            > 1e-6
        ):
            raise ValueError("Original event was revised")
        sub = sites.merge(linked, on=cols, validate="1:1")
        events.append(
            {
                "boundary": e.boundary,
                "district": e.district,
                "mandal": e.mandal,
                "year": e.year,
                "cgwb_decline_m": e.cgwb_change_m,
                "sites": e.sites,
                "supported": int(sub.supported_depth_m.notna().sum()),
                "labels": " | ".join(sub.label),
                "depths_in_site_order_m": " | ".join(
                    "?" if pd.isna(v) else f"{v:g}" for v in sub.supported_depth_m
                ),
            }
        )
    return ap, manual, linked, state, pd.DataFrame(events)
