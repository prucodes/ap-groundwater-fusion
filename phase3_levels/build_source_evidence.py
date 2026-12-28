"""Build an offline, dated comparison from the reviewed source files. Not part of model fitting."""

import argparse
import datetime as dt
import json
from pathlib import Path

import build_nwdp as nw
import evidence_watch as ew
import evidence_water as water
import evidence_wells as wells
import pandas as pd

CIRCLES = {
    "ANANTHAPUR": "ANANTHAPURAMU",
    "ANANTAPUR": "ANANTHAPURAMU",
    "KADAPA": "YSRKADAPA",
    "NELLORE": "SRIPOTTISRIRAMULUNELLORE",
    "CUDDAPAH": "YSRKADAPA",
}
OUT = ew.STORE.parent / "study"
# The git timestamp proves that this exact assessment was already present by this instant.
# A later refresh of unrelated weather fields cannot reset the assessment date.
OCTOBER = "eda67a6e134dcf3f7b10f7931535f9d82837293b"


def csv(data, name):
    data.to_csv(OUT / (name + ".csv"), index=False, float_format="%.7f")


def mandals(ids):
    base = pd.DataFrame(
        [
            (i, r["mandalId"], r["districtName"], r["mandalName"])
            for i, r in enumerate(ids)
        ],
        columns=["boundary", "mandal_id", "district", "mandal"],
    )
    rock = pd.read_csv(wells.DATA / "aquifers.csv")
    base = base.merge(
        rock[["boundary", "mandal_id", "rock_share"]],
        on=["boundary", "mandal_id"],
        validate="1:1",
    )
    assert len(base) == 670
    base["mapped_rock"] = base.rock_share.ge(0.50)
    context = json.loads((nw.APP / "nwdp_context.json").read_bytes())["mandals"]
    base["mapped_command_pct"] = base.mandal_id.map(lambda k: context[k]["commandPct"])
    d = json.loads((nw.APP / "field_signals.json").read_bytes())["assessment"]
    if (
        d["year"] != "2025-2026"
        or ew.sha(ew.serial(d))
        != "85e39bcee9b26ab3fdac02776214a7afa86877eb63e4e20b7691b84c4d8f6fce"
    ):
        raise ValueError("Review assessment vintage and earlier availability evidence")
    records = []
    for j, r in enumerate(d["mandals"]):
        if not r:
            continue
        district_ok = nw.norm(r["district"]).replace(
            "TIRUPATHI", "TIRUPATI"
        ) == nw.norm(base.at[j, "district"])
        err = abs(r["irrigation"] + r["domestic"] + r["industry"] - r["extraction"])
        # No apportionment of ambiguous administrative areas or salinity placeholders.
        status = (
            "different district"
            if not district_ok
            else "multiple units"
            if r.get("others")
            else "check components"
            if err > 0.201
            else "check volume"
            if r["irrigation"] < 0 or r["irrigation"] > r["extraction"] + 0.1
            else "single unit"
        )
        records.append(
            {
                "boundary": j,
                "unit": r["unit"],
                "unit_match": r["match"],
                "assessment_check": status,
                "annual_irrigation_estimate_ham": r["irrigation"]
                if status == "single unit"
                else None,
                "annual_extraction_estimate_ham": r["extraction"]
                if status == "single unit"
                else None,
            }
        )
    base = base.merge(pd.DataFrame(records), on="boundary", how="left", validate="1:1")
    base["assessment_check"] = base.assessment_check.fillna("unmatched")
    return base


def by_name(base):
    # An electrical subdivision is only a name lead, never a service boundary.
    known = {}
    for row in base.itertuples():
        key = (nw.norm(row.district), nw.norm(row.mandal))
        known.setdefault(key, set()).add(row.boundary)
    for i, (name, alias) in wells.ALIASES.items():
        if base.loc[i, "mandal"] != name:
            raise ValueError("Changed place")
        known.setdefault((nw.norm(base.loc[i, "district"]), alias), set()).add(i)
    return {k: next(iter(v)) for k, v in known.items() if len(v) == 1}


def energy(folder, base):
    expected = {
        f"sp{fy}{q}.xlsx": f"20{fy + (q == 3):02d}-{[6, 9, 12, 3][q]:02d}"
        for fy in [23, 24, 25]
        for q in range(4)
    }
    expected.update({"utility2.xlsx": "2026-09", "utility3.xlsx": "2026-06"})
    receipt, groups = [], []
    names = by_name(base)
    for file, period in expected.items():
        f = folder / file
        raw = f.read_bytes()
        meta = json.loads((folder / (file + ".json")).read_text())
        row = {"file": file, "expected_quarter": period, "seen_utc": meta["retrieved"]}
        if file == "sp231.xlsx":
            receipt.append({**row, "status": "held_missing_subdivisions"})
            continue
        q, readings = water.feeder_book(raw)
        if q["quarter_end"] != period:
            receipt.append(
                {**row, "status": "held_wrong_period", "quarter_end": q["quarter_end"]}
            )
            continue
        receipt.append({**row, "status": "accepted", **q})
        x = pd.DataFrame(readings)
        x["pdf_or_book_seen_utc"] = meta["retrieved"]
        groups.append(x)
    book = pd.DataFrame(receipt)
    if book.loc[book.status == "accepted", "quarter_end"].duplicated().any():
        raise ValueError("Repeated accounting period")
    csv(book.sort_values("expected_quarter"), "utility_quarters")
    raw = pd.concat(groups)
    if raw.duplicated(["quarter_end", "feeder_code"]).any():
        raise ValueError("Repeated feeder in a quarter")
    fields = [
        "quarter_end",
        "circle",
        "division",
        "subdivision",
        "pdf_or_book_seen_utc",
    ]
    periods = raw.groupby(fields, as_index=False).agg(
        feeders=("feeder_code", "size"),
        received_mu=("received_mu", "sum"),
        zeroes=("received_mu", lambda f: (f == 0).sum()),
    )

    def locate(r):
        district = nw.norm(r.circle)
        return names.get((CIRCLES.get(district, district), nw.norm(r.subdivision)))

    periods["boundary_lead"] = pd.array(
        [locate(r) for r in periods.itertuples()], dtype="Int64"
    )
    periods.loc[
        periods.duplicated(["quarter_end", "boundary_lead"], False)
        | periods.feeders.lt(3),
        "boundary_lead",
    ] = pd.NA
    csv(periods, "electrical_subdivisions")
    return periods


def flows(folder):
    tables = {"tb": [], "ap": []}
    omissions = []
    for f in sorted((folder / "pilot").glob("*[0-9]")):
        if f.name == "ap20261228":
            continue
        date = dt.datetime.strptime(f.name[2:], "%Y%m%d").date()
        key = f.name[:2]
        meta = json.loads(Path(str(f) + ".json").read_text())
        t = dt.datetime.fromisoformat(meta["retrieved"])
        if key == "ap":
            rows = water.ap_outlets(f.read_bytes(), date, t)
        else:
            if (
                b"CANAL DISCHARGES" not in f.read_bytes()
                and b"Outflow Details" in f.read_bytes()
            ):
                omissions.append(
                    {
                        "date": str(date),
                        "source": "board",
                        "reason": "no canal table",
                        "seen_utc": t.isoformat(),
                    }
                )
                continue
            rows = water.tb_outlets(f.read_bytes(), date)
        tables[key].extend([dict(v, seen_utc=t.isoformat()) for v in rows])
    csv(pd.DataFrame(omissions), "held_dates")
    for key, x in tables.items():
        f = pd.DataFrame(x)
        assert not f.duplicated(["date", "system", "outlet"]).any()
        csv(f, key + "_outlets")
        print(
            key,
            len(f),
            f.date.nunique(),
            f.actual_cusecs.count(),
            f.actual_cusecs.gt(0).sum(),
        )
    csv(pd.DataFrame(water.drawals((folder / "tbutil").read_bytes())), "board_annual")
    gate = ew.records((folder / "sc26.csv").read_bytes(), "ap-gates")
    csv(pd.DataFrame(gate["station_days"]), "scada_days")


def manifest(folder):
    paths = [
        folder / n
        for n in [
            "manual.csv",
            "manualcg",
            "manualap",
            "tbutil",
            "sc26.csv",
            "cgcat2.csv",
            "tcg26.csv",
        ]
    ]
    for pattern in [
        "registry*1",
        "checks*1",
        "sp2?[0-3].xlsx",
        "utility[23].xlsx",
        "pilot/*[0-9]",
    ]:
        paths.extend(sorted(folder.glob(pattern)))
    files = {}
    for f in paths:
        meta = json.loads(Path(str(f) + ".json").read_bytes())
        assert f.stat().st_size == meta["bytes"] and meta["status"] == 200
        files[str(f.relative_to(folder))] = {
            "url": meta["url"],
            "retrieved": meta["retrieved"],
            "http_last_modified": meta["modified"],
            "sha256": ew.sha(f.read_bytes()),
            "bytes": f.stat().st_size,
        }
    p = OUT / "inputs.json"
    if p.exists() and json.loads(p.read_bytes()) != files:
        raise ValueError("Archive differs from reviewed files")
    p.write_text(json.dumps(files, indent=1, sort_keys=True) + "\n")


def run(folder):
    OUT.mkdir(parents=True, exist_ok=True)
    manifest(folder)
    ids, names, areas = nw.geography()
    base = mandals(ids)
    ap, man, cg, tel, events = wells.inventory(folder, ids, names, areas, OUT)
    periods = energy(folder, base)
    flows(folder)
    active = cg[cg.decision == "supported"].copy()
    for label, df in [
        ("state_manual", ap),
        ("cg_manual", man),
        ("state_telemetric", tel),
        ("cg_matched", active),
    ]:
        site = (
            df.groupby(["boundary", "lat", "lon"]).depth_m.median().groupby("boundary")
        )
        base[label + "_locations"] = (
            base.boundary.map(site.size()).fillna(0).astype(int)
        )
        base[label + "_median_depth_m"] = base.boundary.map(site.median())
    base["quarters_with_electricity_name_lead"] = (
        base.boundary.map(periods.groupby("boundary_lead").quarter_end.nunique())
        .fillna(0)
        .astype(int)
    )
    base["central_utility_month_leads"] = (
        base.boundary.map(
            pd.read_csv(wells.DATA / "power.csv").groupby("boundary").month.nunique()
        )
        .fillna(0)
        .astype(int)
    )
    csv(base, "mandal_coverage")
    events = events.merge(
        base.drop(columns=["mandal", "district"]), on="boundary", validate="m:1"
    )
    csv(events.sort_values("cgwb_decline_m", ascending=False), "original_33")
    for group in [base, base[base.mapped_rock]]:
        print(
            "mandals",
            len(group),
            "annual",
            group.annual_irrigation_estimate_ham.notna().sum(),
        )
        print(group.filter(regex="locations|leads|name_lead").gt(0).sum().to_dict())
        print(group.filter(regex="locations").sum().to_dict())
    print(
        events.groupby("mapped_rock").agg(
            {"sites": "sum", "supported": "sum", "year": "size"}
        )
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder", type=Path)
    run(args.parse_args().folder)
