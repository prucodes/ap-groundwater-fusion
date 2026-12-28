"""Independent extension of the AGL sample. No operational or issued model reads this directory."""

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import evidence_watch as watch
import pandas as pd
import pump_power as power
import pump_satellite as sat

ROOT = sat.DATA / "hydraulics"
# Section labels on either side of the SEC prefix change in the 2026 schedules.
# A section can span a boundary. Keep the paired substation and feeder for every observation.
SECTIONS = {
    277: ("MACHARALRURAL MACHERLARURAL MACHERLARURALS", "PALNADU"),
    337: ("PDORNAL PDORNALA DORNALA", "PRAKASAM MARKAPURAM ONGOLE"),
    341: ("SMAGULURU SANTHAMAGULURU", "BAPATLA PRAKASAM"),
    349: ("ADDANKIRURALS ADDANKIRURAL", "BAPATLA PRAKASAM"),
    356: ("KONAKALAMITLA KONAKANAMITLA", "PRAKASAM MARKAPURAM ONGOLE"),
    380: ("PONNALURU", "PRAKASAM ONGOLE"),
}
REGIONS = {
    (section, circle): b
    for b, (names, circles) in SECTIONS.items()
    for section in names.split()
    for circle in circles.split()
}
DIVISIONS = {
    "Gooty": ("Anantapur", [547]),
    "Hindupur": ("Sri Sathya Sai", [587, 593, 601]),
    "Yemmiganur": ("Kurnool", [491, 494]),
    "Dhone": ("Nandyal", [526]),
}


def section_rows(text, month):
    rows = []
    for page, part in enumerate(text.split("\f"), 1):
        for line in part.splitlines():
            m = re.match(r"^\s*(\d+)\s+(.*)", line)
            if not m:
                continue
            t = m[2].rsplit(None, 4)
            if len(t) != 5:
                continue
            # Some pages have only one space at the station/section column edge.
            fields = re.split(r"\s{2,}|(?<=Station) (?=[A-Z])", t[0].strip())
            if len(fields) != 4:
                continue
            feeder, sub, sec, circle = map(power.norm, fields)
            sec = sec.removeprefix("SEC")
            b = REGIONS.get((sec, circle))
            if b is None:
                continue
            try:
                total, n, load, ag = map(float, t[1:])
            except ValueError:
                continue
            f = feeder.removeprefix("11KV")
            s = sub.removeprefix("3311KV").removesuffix("SUBSTATION").removesuffix("SS")
            if len(f) < 3 or len(s) < 3:
                continue
            valid = (
                0 < total <= 10
                and 1 <= n <= 10000
                and n.is_integer()
                and 0 < load <= 100000
                and 0 <= ag <= total
            )
            if not all(pd.notna(v) and abs(v) < 1e9 for v in (total, n, load, ag)):
                continue
            rows.append(
                {
                    "month": month,
                    "page": page,
                    "row": int(m[1]),
                    "boundary": b,
                    "circle": circle,
                    "section": sec,
                    "key": s + "|" + f,
                    "services": n,
                    "load": load,
                    "feeder_mu": total,
                    "ag_mu": ag,
                    "check": "ok" if valid else "range_hold",
                }
            )
    if not rows:
        return []
    df = pd.DataFrame(rows)
    df.loc[df.duplicated(["key"], keep=False), "check"] = "duplicate_hold"
    return df.to_dict("records")


def collect(archive=None):
    directory = ROOT / "sections"
    directory.mkdir(exist_ok=True)
    for receipt in sorted((sat.DATA / "power").glob("*.json")):
        file = directory / receipt.name
        r = json.loads(receipt.read_bytes())
        m = r["month"]
        digest = r["sha256"]
        if file.exists():
            saved = json.loads(file.read_bytes())
            if (saved["sha256"], saved["month"]) != (digest, m):
                raise ValueError("Section receipt mismatch")
            continue
        if not re.fullmatch(
            r"https://www\.apcpdcl\.in/apercfreeagl-\d\d/Free-agricultural-sales-data-month-of-[a-zA-Z0-9-]+\.pdf",
            r["url"],
        ):
            raise ValueError("Unrecognised monthly origin")
        if any(directory.glob(m + "-*.json")):
            raise ValueError("Revised edition needs review")
        if archive:
            path = archive / r["url"].split("month-of-")[-1]
            body = path.read_bytes()
        else:
            body = watch.download(r["url"])[0]
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError("Changed report. Keep the saved edition")
        status, rows = power.report(body, m, extractor=section_rows)
        data = {
            "month": m,
            "sha256": digest,
            "url": r["url"],
            "first_receipt_utc": r["recorded_utc"],
            "reviewed_utc": sat.now(),
            "status": status,
            "rows": rows,
        }
        with file.open("x") as stream:
            stream.write(
                json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
            )


def central():
    entries = [
        json.loads(p.read_bytes()) for p in sorted((ROOT / "sections").glob("*.json"))
    ]
    if len({e["month"] for e in entries}) != len(entries):
        raise ValueError("Do not mix electricity versions")
    df = pd.DataFrame(
        [dict(row, receipt=e["reviewed_utc"]) for e in entries for row in e["rows"]]
    )
    scans = pd.read_csv(ROOT / "central_scans.csv")
    if (
        scans.duplicated(["month", "page", "row"]).any()
        or scans.duplicated(["month", "key"]).any()
    ):
        raise ValueError("Duplicate transcribed row")
    frozen = pd.read_csv(ROOT / "fixed_feeders.csv")
    for month, group in scans.groupby("month"):
        item = next(e for e in entries if e["month"] == month)
        if (
            not group.sha256.eq(item["sha256"]).all()
            or item["rows"]
            or set(zip(group.boundary, group.key))
            != set(zip(frozen.boundary, frozen.key))
            or (
                group.reviewed_utc.map(dt.datetime.fromisoformat)
                < dt.datetime.fromisoformat(item["first_receipt_utc"])
            ).any()
        ):
            raise ValueError("Scan scope or version mismatch")
    scans["check"] = "range_hold"
    good = (
        scans.feeder_mu.gt(0)
        & scans.feeder_mu.le(10)
        & scans.ag_mu.between(0, scans.feeder_mu)
        & scans.services.between(1, 10000)
        & scans.services.mod(1).eq(0)
    )
    scans.loc[good, "check"] = "ok"
    df = pd.concat(
        [df, scans.rename(columns={"reviewed_utc": "receipt"})], ignore_index=True
    )
    ok = df[df.check.eq("ok")].copy()
    stable, monthly = power.stable_panel(ok)
    stable = stable.sort_values(["boundary", "key"])
    # Even a changed parser must never substitute a new core silently.
    pd.testing.assert_frame_equal(
        stable.reset_index(drop=True), frozen, check_dtype=False
    )
    complete = monthly.dropna(subset=["ag_kwh_per_service"])
    return df, complete


def south():
    covers = pd.read_csv(ROOT / "southern_reports.csv")
    if covers.duplicated(["month", "circle"]).any():
        raise ValueError("Duplicate division source")
    records = []
    for r in covers.itertuples():
        if r.review not in {"checked", "rounding"}:
            continue
        diff = r.a_mu + r.b_mu + r.c_mu - r.published_mu
        if (
            not abs(diff) <= (0.010001 if r.review == "rounding" else 0.000001)
            or min(r.a_mu, r.b_mu, r.c_mu) < 0
        ):
            raise ValueError("Check the circle reconciliation")
        values = {r.division_a: r.a_mu, r.division_b: r.b_mu, r.division_c: r.c_mu}
        for name, (circle, _) in DIVISIONS.items():
            if circle == r.circle:
                records.append(
                    {
                        "month": r.month,
                        "circle": circle,
                        "division": name,
                        "assessed_ag_mu": values[name],
                        "sum_minus_published_mu": round(diff, 4),
                        "page": r.page,
                        "received_utc": r.received_utc,
                    }
                )
    return pd.DataFrame(records)


def short_windows(df):
    """Fixed six-month window for incomplete groups. Excluded from the trial."""
    early = df[
        df.boundary.isin([341, 349])
        & df.month.between("2025-06", "2025-11")
        & df.check.eq("ok")
    ]
    g = early.groupby(["boundary", "key"]).services.agg(["min", "max", "size"])
    ok = g[(g["size"] == 6) & (g["max"] <= 1.25 * g["min"])].reset_index()
    selected = early.merge(
        ok[["boundary", "key"]], on=["boundary", "key"], validate="m:1"
    )
    return monthly_sample(selected, "boundary")


def monthly_sample(data, column):
    m = data.groupby([column, "month"], as_index=False).agg(
        feeders=("key", "size"),
        services=("services", "sum"),
        assessed_ag_mu=("ag_mu", "sum"),
    )
    m = m[m.feeders.ge(3)].copy()
    m["kwh_per_service"] = (1e6 * m.assessed_ag_mu / m.services).round(4)
    return m


def southern_sample():
    data = pd.read_csv(ROOT / "southern_sample.csv")
    data["key"] = data.substation.fillna("") + "|" + data.feeder_or_code
    if data.duplicated(["group", "month", "key"]).any() or set(data.month) != {
        "2026-06",
        "2026-07",
        "2026-08",
    }:
        raise ValueError("Inconsistent scan sample")
    if (data.services <= 0).any() or data.services.isna().any():
        raise ValueError("Check service counts")
    g = (
        data.groupby(["group", "key"])
        .services.agg(["min", "max", "size"])
        .reset_index()
    )
    g["consistent"] = g["size"].eq(3) & g["max"].le(1.25 * g["min"])
    paired = data.merge(g, on=["group", "key"], validate="m:1")
    usable = (
        paired.consistent
        & paired.assessed_ag_mu.between(0, paired.feeder_mu)
        & paired.feeder_mu.gt(0)
    )
    matched = paired[usable].copy()
    matched = matched[matched.groupby(["group", "key"]).month.transform("size").eq(3)]
    return g, monthly_sample(
        matched.rename(columns={"assessed_ag_mu": "ag_mu"}), "group"
    )


def extend_issue(source, monthly, at, already_listed):
    """Only the new groups. Copy the already-issued signals without recalculating them."""
    import pump_trial as trial

    m = source["month"]
    if (
        trial.calendar(at) != pd.Period(m, "M") + 1
        or dt.datetime.fromisoformat(source["issued_utc"]) > at
        or already_listed
    ):
        return None
    prior = monthly[monthly.month.eq(str(pd.Period(m, "M") - 12))].set_index("boundary")
    rows = []
    for r in source["records"]:
        b = r["boundary"]
        if (
            r["signal"] is None
            or b not in prior.index
            or r["power_reference"] is not None
        ):
            continue
        seen = prior.loc[b, "power_recorded_utc"]
        if dt.datetime.fromisoformat(seen) > at:
            continue
        rows.append(
            {
                "boundary": b,
                "mandal": r["mandal"],
                "signal": r["signal"],
                "rain_only": r["rain_only"],
                "contrast": r["contrast"],
                "power_reference": float(prior.loc[b, "ag_kwh_per_service"]),
                "reference_seen_utc": seen,
                "station_codes": [],
            }
        )
    if not rows:
        return None
    return {
        "month": m,
        "well_target": source["well_target"],
        "issued_utc": at.isoformat(),
        "original_issued_utc": source["issued_utc"],
        "scope": "additional_energy_only",
        "records": rows,
    }


def independent_checks(monthly):
    import pump_analysis as study
    import pump_trial as trial

    path = ROOT / "prospective"
    issues = path / "issues"
    pairs = path / "pairs"
    for directory in [issues, pairs]:
        directory.mkdir(exist_ok=True, parents=True)
    at = dt.datetime.now(dt.UTC)
    m = str(trial.calendar(at) - 1)
    output = issues / (m + ".json")
    source = trial.ROOT / "issues" / output.name
    if source.exists() and not output.exists():
        listed = trial.power_already_listed(m, at) or any(
            (sat.DATA / "power").glob(m + "-*.json")
        )
        issue = extend_issue(trial.checked(source), monthly, at, listed)
        if issue:
            issue["original_sha256"] = sat.digest(source.read_bytes())
            issue["fixed_feeders_sha256"] = sat.digest(
                (ROOT / "fixed_feeders.csv").read_bytes()
            )
            trial.lock(output, issue)
    status = []
    for file in sorted(issues.glob("*.json")):
        obj = trial.checked(file)
        if (
            sat.digest((trial.ROOT / "issues" / file.name).read_bytes())
            != obj["original_sha256"]
            or sat.digest((ROOT / "fixed_feeders.csv").read_bytes())
            != obj["fixed_feeders_sha256"]
        ):
            raise ValueError("Issued inputs have changed")
        trial.score(obj, monthly, pd.DataFrame(), at, pairs)
        values = [
            trial.checked(p) for p in sorted(pairs.glob(file.stem + "-*-energy.json"))
        ]
        item = {
            "input_month": file.stem,
            "kind": "additional_energy_only",
            "planned": len(obj["records"]),
            "scored": len(values),
            "pending": len(obj["records"]) - len(values),
        }
        for k in ("signal", "rain_only", "contrast"):
            eligible = [v for v in values if v[k] is not None]
            item[k + "_rho"] = (
                study.corr(
                    pd.Series([v[k] for v in eligible]),
                    pd.Series([v["value"] for v in eligible]),
                )
                if len(eligible) >= 4
                else None
            )
        status.append(item)
    (path / "status.json").write_text(
        json.dumps(status, allow_nan=False, indent=2) + "\n"
    )
    print("Additional section checks", status[-1:])


def snapshots(df, monthly):
    """Do not revise the previous research panel or any forecast."""
    import pump_analysis as study

    covers = south()
    audits, spots = southern_sample()
    old = pd.read_csv(sat.DATA / "study/monthly.csv")
    # Replace nothing. Only add energy when the previous observation was absent.
    new = monthly[["boundary", "month", "ag_kwh_per_service"]].copy()
    both = old.merge(
        new,
        on=["boundary", "month"],
        suffixes=("", "_added"),
        how="left",
        validate="1:1",
    )
    if (both.ag_kwh_per_service.notna() & both.ag_kwh_per_service_added.notna()).any():
        raise ValueError("Extension must not touch earlier groups")
    both["decline_m"] = both.screened_decline_m
    results = []
    for label, series in [
        ("original", both.ag_kwh_per_service),
        ("additional", both.ag_kwh_per_service_added),
        ("expanded", both.ag_kwh_per_service.fillna(both.ag_kwh_per_service_added)),
    ]:
        x = both.assign(ag_kwh_per_service=series)
        match = study.matched_controls(x)[0]
        results.append(match[match["sample"].eq("all")].assign(sample=label))
    sites = pd.read_csv(sat.DATA / "study/site_months.csv")
    sites = sites[sites.boundary.isin([351, 353, 357, 372])]
    sites = sites[
        [
            "boundary",
            "label",
            "station_code",
            "month",
            "median_m",
            "supported_depth_m",
            "repeat_hold",
        ]
    ].copy()
    sites["screened_depth_to_water_m"] = sites.median_m.where(~sites.repeat_hold)
    sites = sites.rename(
        columns={
            "median_m": "original_depth_to_water_m",
            "supported_depth_m": "well_depth_m",
        }
    )
    for name, table in [
        ("southern_divisions", covers),
        ("southern_checks", audits),
        ("southern_three_month", spots),
        ("central_six_month", short_windows(df)),
        ("screened_comparison", pd.concat(results)),
        ("monitoring_depths", sites),
    ]:
        table.to_csv(ROOT / (name + ".csv"), index=False, float_format="%.6f")


def review_queue():
    """Keep scans and changed files visible even when a utility report has no usable rows."""
    reviews = {
        r.sha256 for r in pd.read_csv(ROOT / "southern_reports.csv").itertuples()
    }
    scanned = set(pd.read_csv(ROOT / "central_scans.csv").sha256)
    queue = {}
    for file in sorted((ROOT / "sections").glob("*.json")):
        receipt = json.loads(file.read_bytes())
        reviews.add(receipt["sha256"])
        if receipt["status"].startswith("review") and receipt["sha256"] not in scanned:
            queue[receipt["sha256"]] = {
                "url": receipt["url"],
                "seen_utc": receipt["first_receipt_utc"],
                "reason": receipt["status"],
            }
    for c in watch.history(watch.STORE):
        if (
            c["status"] == "failed"
            or not c["key"].startswith("monthly-pdf/")
            or c["sha256"] in reviews
        ):
            continue
        queue.setdefault(
            c["sha256"],
            {
                "url": c["url"],
                "seen_utc": c["first_seen_utc"],
                "reason": "unreviewed_or_changed",
            },
        )
    (ROOT / "review_queue.json").write_text(
        json.dumps(queue, sort_keys=True, indent=2) + "\n"
    )
    print("Reports awaiting section or division checks", len(queue))


def run(archive=None, online=False, rebuild=False):
    if archive or online:
        collect(archive)
    df, monthly = central()
    if rebuild:
        snapshots(df, monthly)
    monthly.to_csv(ROOT / "additional_monthly.csv", index=False, float_format="%.6f")
    independent_checks(monthly)
    review_queue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    run(**vars(parser.parse_args()))
