"""Reproduce the separate historical electricity samples from retained utility files."""

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path

import evidence_monitor as monitor
import evidence_water as water
import pandas as pd
import pump_sections as ps
from evidence_monitor import ROOT

DATA = ROOT.parents[1]


def write(tbl, name):
    tbl.to_csv(ROOT / (name + ".csv"), index=False, float_format="%.8g")


def quarter_inputs(home):
    books = pd.read_csv(DATA / "source_evidence/study/utility_quarters.csv")
    reports = []
    for x in books[
        books.status.eq("accepted") & books.expected_quarter.ge("2024-06")
    ].itertuples():
        f = home / x.file
        meta = json.loads(Path(str(f) + ".json").read_bytes())
        body = f.read_bytes()
        if len(body) != meta["bytes"] or meta["retrieved"] != x.seen_utc:
            raise ValueError("Review download version")
        info, rows = water.feeder_book(body)
        if info["quarter_end"] != x.expected_quarter or len(rows) != x.feeders:
            raise ValueError("Quarter or population mismatch")
        for row in monitor.circuits(rows):
            reports.append(
                dict(
                    quarter=x.expected_quarter,
                    **row,
                    received_utc=x.seen_utc,
                    url=meta["url"],
                    sha256=hashlib.sha256(body).hexdigest(),
                )
            )
    a = pd.DataFrame(reports)
    if (
        a.duplicated(["quarter", "code"]).any()
        or not a.status.eq("usable").all()
        or a.quarter.nunique() != 10
    ):
        raise ValueError("Review fixed circuit identities")
    write(a, "quarterly_inputs")


def legacy(text, month, ids):
    import calendar

    stamp = dt.date.fromisoformat(month + "-01")
    if not re.search(
        calendar.month_abbr[stamp.month].upper()
        + r"[A-Z]{0,6}(?:20)?"
        + str(stamp.year % 100),
        ps.power.norm(text),
    ) or "KWH" not in ps.power.norm(text):
        raise ValueError("Missing period or units " + month)
    rows = []
    for page, part in enumerate(text.split("\f"), 1):
        for line in part.splitlines():
            m = re.search(r"\b(303[0-9]{9})\b", line)
            if not m or m[1] not in ids:
                continue
            t = line[m.end() :].replace(",", "").split()
            i = t.index("6.2")
            num = [float(x) for x in t[:i] if re.fullmatch(r"[\d.]+", x)]
            if len(num) not in [1, 2] or i + 2 != len(t):
                raise ValueError("Review account columns")
            total = num[0]
            other = num[1] if len(num) == 2 else None
            ag = float(t[-1])
            # A blank stays blank. Test the published total against the 6.2% loss formula.
            residual = total * 0.938 - (other or 0) - ag
            if not (0 < ag <= total and abs(residual) <= 1):
                raise ValueError("Unreconciled legacy account")
            rows.append(
                {
                    "month": month,
                    "boundary": ids[m[1]],
                    "code": m[1],
                    "pdf_page": page,
                    "feeder_kwh": total,
                    "other_kwh": other,
                    "assessed_ag_kwh": ag,
                    "residual_kwh": round(residual, 4),
                }
            )
    if sorted(r["code"] for r in rows) != sorted(ids):
        raise ValueError("Duplicated or missing feeder")
    return rows


def central(home):
    urls = json.loads((home / "urls.json").read_bytes())
    sources = pd.read_csv(DATA / "local_study/power_sources.csv")
    old = []
    additional = []
    for f in sources[sources.month.between("2024-04", "2025-05")].itertuples():
        file = home / (urls[f.url] + ".pdf")
        if hashlib.sha256(file.read_bytes()).hexdigest() != f.sha256:
            raise ValueError("Source changed")
        txt = subprocess.check_output(["pdftotext", "-layout", str(file), "-"]).decode()
        if f.month == "2024-04":
            ids = {}
            for line in txt.splitlines():
                m = re.search(r"\b(303[0-9]{9})\b", line)
                if m and ("ADDANKI RURALS" in line or "S.MAGULURU" in line):
                    ids[m[1]] = 349 if "ADDANKI RURALS" in line else 341
            if len(ids) != 20:
                raise ValueError("Legacy sample changed")
        if f.month < "2025-04":
            old.extend(legacy(txt, f.month, ids))
        elif ps.power.verify_period(txt, f.month):
            additional.extend(ps.section_rows(txt, f.month))
    write(pd.DataFrame(old), "central_legacy")
    a = pd.DataFrame(additional)
    a = a[a.boundary.isin([341, 349])]
    write(a, "central_early")
    orig = ps.central()[0]
    full = pd.concat([a, orig[orig.month.le("2026-01")]], ignore_index=True)
    keys = []
    for b, n in [(341, 10), (349, 9)]:
        x = full[full.boundary.eq(b) & full.check.eq("ok")]
        g = x.groupby("key").services.agg(["size", "max", "min"])
        fixed = g[(g["size"] == n) & (g["max"] <= 1.25 * g["min"])].index
        sub = x[x.key.isin(fixed)].copy()
        if (
            sub.duplicated(["key", "month"]).any()
            or len(fixed) < 3
            or sub.month.nunique() != n
        ):
            raise ValueError("Review window")
        keys.append(sub)
    keep = pd.concat(keys)
    write(keep[["boundary", "key"]].drop_duplicates(), "central_keys")
    write(ps.monthly_sample(keep, "boundary"), "central_months")


def south():
    ids = pd.read_csv(ROOT / "circuit_ids.csv").dropna(subset=["group"])
    extra = pd.read_csv(ROOT / "south_scans.csv")
    reports = pd.read_csv(ps.ROOT / "southern_reports.csv")
    if not set(zip(extra.month, extra.sha256)) <= set(
        zip(reports.month, reports.sha256)
    ):
        raise ValueError("Unknown scan")
    original = pd.read_csv(ps.ROOT / "southern_sample.csv")
    old = original[original.group.isin(ids.group)].drop(columns="section")
    old.loc[old.group.eq("Gooty") & old.month.eq("2026-08"), "review"] = (
        "services_shift"
    )
    joined = pd.concat([extra.drop(columns="code"), old], ignore_index=True)
    a = joined.merge(
        ids, how="left", on=["group", "substation", "feeder_or_code"], validate="m:1"
    )
    if (
        a.code.isna().any()
        or a.duplicated(["month", "code"]).any()
        or a.duplicated(["month", "pdf_page", "serial"]).any()
    ):
        raise ValueError("Check crosswalk")
    if not (
        a.services.gt(0) & a.feeder_mu.gt(0) & a.assessed_ag_mu.between(0, a.feeder_mu)
    ).all():
        raise ValueError("Out of range")
    clean = a[a.review.isna()].copy()
    counts = clean.groupby("code").services.agg(["min", "max"])
    if (counts["max"] > 1.25 * counts["min"]).any():
        raise ValueError("Service count discontinuity")
    months = clean.groupby(["section", "month"], as_index=False).agg(
        feeders=("code", "size"),
        services=("services", "sum"),
        feeder_mu=("feeder_mu", "sum"),
        assessed_ag_mu=("assessed_ag_mu", "sum"),
    )
    if months.feeders.ne(months.section.map(ids.section.value_counts())).any():
        raise ValueError("Incomplete fixed group")
    months["ag_kwh_per_service"] = months.assessed_ag_mu * 1e6 / months.services
    write(months, "south_months")
    # Compare the same input quantity across independent formats. Never compare an
    # assessed farm component to a whole quarter of mixed feeder energy.
    clean["quarter"] = (
        pd.PeriodIndex(clean.month, freq="M").asfreq("Q").end_time.strftime("%Y-%m")
    )
    clean["precision"] = clean.section.map(
        {"GOOTY": 0.001, "DHONE": 0.001, "YEMMIGANUR": 0.01, "GUDUR": 0.01}
    )
    totals = clean.groupby(["quarter", "section", "code"], as_index=False).agg(
        n=("month", "size"),
        monthly_input_mu=("feeder_mu", "sum"),
        unit=("precision", "first"),
    )
    book = pd.read_csv(ROOT / "quarterly_inputs.csv")
    chk = totals[totals.n.eq(3)].merge(
        book, on=["quarter", "section", "code"], how="left", validate="1:1"
    )
    if chk.input_mu.isna().any():
        raise ValueError("Quarter mismatch")
    chk["difference_mu"] = chk.monthly_input_mu - chk.input_mu
    chk["rounding_bound_mu"] = 1.5 * chk.unit + 0.00005
    chk["within_rounding"] = chk.difference_mu.abs().le(chk.rounding_bound_mu + 1e-9)
    chk["difference_mu"] = chk.difference_mu.round(8)
    write(
        chk[
            [
                "quarter",
                "section",
                "code",
                "monthly_input_mu",
                "input_mu",
                "difference_mu",
                "rounding_bound_mu",
                "within_rounding",
            ]
        ],
        "input_comparison",
    )

    spot = pd.read_csv(ROOT / "south_spot_checks.csv")
    if (
        spot.duplicated(["code", "month"]).any()
        or not spot.assessed_ag_mu.between(0, spot.feeder_mu).all()
    ):
        raise ValueError("Check held rows")
    comparison = spot.groupby("code").services.agg(["min", "max", "size"])
    comparison["service_ratio"] = comparison["max"] / comparison["min"]
    comparison["jul_aug_mu"] = (
        spot[spot.month.ge("2026-07")].groupby("code").feeder_mu.sum(min_count=2)
    )
    q3 = book[book.quarter.eq("2026-09")].set_index("code")
    comparison["section"] = q3.section
    comparison["jul_sep_mu"] = q3.input_mu
    comparison["exceeds_quarter"] = (
        comparison.jul_aug_mu > comparison.jul_sep_mu + 0.00015
    )
    comparison["decision"] = "review_only"
    write(comparison.reset_index(), "spot_holds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--central", type=Path)
    parser.add_argument("--books", type=Path)
    opts = parser.parse_args()
    if opts.central:
        central(opts.central)
    if opts.books:
        quarter_inputs(opts.books)
    south()
