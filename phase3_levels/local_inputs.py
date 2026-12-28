"""Offline inputs for the parallel local study. No production predictions written."""

from pathlib import Path
import hashlib
import json

import geopandas as gp
import numpy as np
import pandas as pd
import shapely as sh
import build_nwdp as nw

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "local_study"
RAW = HERE.parent / "data/raw/nwdp"
MAP_URL = "https://nwdp.nwic.gov.in/dataset/f80c0064-427b-4d84-addf-59415c162c46/resource/73d4f873-0a8d-4708-8a2a-783fc3fa40e4/download/major_principal_aquifer.zip"
ROCK = "BG GR BS CK GN IN KH QZ SC".split()
ALIASES = {
    381: ("PEDACHERLO PALLE", "PCPALLI"),
    659: ("PALAMANER", "PALAMANERU"),
    456: ("PULIVENDLA", "PULIVENDULA"),
    598: ("AMADAGUR", "AMADAGURU"),
}


def geology(ids, areas):
    path = RAW / "principal.zip"
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "590eb082a90e1ac21e23299bccb5d5ad3021f89d74e2e8bd8d63caeebf8d0663"
    ):
        raise ValueError("Review the new aquifer map before use")
    g = gp.read_file(f"/vsizip/{path}/Major_Principal_Aquifer.shp")
    shapes = gp.GeoSeries(areas, crs=4326)
    bounds = sh.box(*shapes.to_crs(g.crs).total_bounds).buffer(30000)
    parts = g.explode(index_parts=True).reset_index(drop=True)
    pieces = parts.iloc[parts.sindex.query(bounds)].copy()
    pieces.geometry = sh.intersection(sh.make_valid(pieces.geometry.values), bounds)
    pieces = pieces[~pieces.is_empty].to_crs(nw.CRS)
    places = shapes.to_crs(nw.CRS)
    shares = {}
    for code, group in pieces.groupby("pas_code"):
        polygons = group.geometry.values
        tree = sh.STRtree(polygons)

        def covered(area):
            relevant = polygons[tree.query(area)]
            if not len(relevant):
                return 0.0
            return sh.union_all(sh.intersection(relevant, area)).area / area.area

        shares["frac_" + code] = [covered(p) for p in places]
    out = pd.DataFrame(shares)
    out["mapped"] = out.sum(axis=1)
    if out.mapped.max() > 1.002:
        raise ValueError("Overlapping geologies")
    out["dominant"] = (
        out[list(shares)].idxmax(axis=1).str[5:].where(out.mapped > 0.5, "unknown")
    )
    out["rock_share"] = out.reindex(
        columns=["frac_" + c for c in ROCK], fill_value=0
    ).sum(axis=1)
    out.insert(0, "boundary", out.index)
    out.insert(1, "mandal_id", [r["mandalId"] for r in ids])
    out.insert(2, "mandal", [r["mandalName"] for r in ids])
    out.to_csv(DATA / "aquifers.csv", index=False, float_format="%.8f")
    print(out.mapped.describe(), out.dominant.value_counts())


def wells(ids, names, areas):
    raw = pd.read_csv(
        nw.checked_file(RAW, "monthly.csv", False), encoding="latin1", low_memory=False
    )
    clean, locs, audit = nw.screen(raw)
    for i, (name, alias) in ALIASES.items():
        if ids[i]["mandalName"] != name:
            raise ValueError("Boundary order changed")
        names[i].add(alias)
    match = nw.unique_matches(locs, areas, names)
    bottom = pd.to_numeric(raw["Well Depth, m"], errors="coerce")
    meta = pd.DataFrame({"id": raw["Well ID"], "bottom": bottom}).drop_duplicates()
    meta = meta[~meta.id.duplicated(False) & meta.bottom.between(1, 500)]
    a = clean.merge(match, on="id", validate="m:1").merge(meta, on="id", validate="m:1")
    a["completion"] = np.where(a.bottom <= 30, "shallow", "deep")
    # Count a position once within a completion class, even with multiple instruments.
    out = a.groupby(
        ["boundary", "completion", "site", "month"], as_index=False
    ).depth.median()
    out.to_csv(
        DATA / "ap_months.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )
    print(
        audit,
        out.groupby("completion").agg(
            {"site": "nunique", "boundary": "nunique", "month": "size"}
        ),
    )
    man = raw[["Latitude", "Longitude"]].drop_duplicates().dropna().to_numpy()
    sensors = json.loads((HERE / "data/sensor_station_daily.json").read_bytes())[
        "stations"
    ]
    tele = pd.read_csv(DATA / "state_telemetry_xy.csv")
    xy = np.vstack(
        [
            man,
            np.array([s[1:3] for s in sensors], float),
            tele[["lat", "lon"]].to_numpy(),
        ]
    )
    pd.DataFrame(xy, columns=["lat", "lon"]).dropna().drop_duplicates().sort_values(
        ["lat", "lon"]
    ).to_csv(DATA / "reference_xy.csv", index=False)


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    ids, names, areas = nw.geography()
    wells(ids, names, areas)
    geology(ids, areas)
