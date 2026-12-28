"""Public utility section leads. Agricultural assessments are unmetered proxies only."""

import calendar
import datetime as dt
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import evidence_watch as watch
import pandas as pd
from pump_satellite import DATA, HERE, cohort, now


def norm(v):
    return re.sub(r"[^A-Z0-9]", "", v.upper())


def extract(text, month):
    aliases = {
        norm(r.mandal): r.boundary
        for r in cohort().itertuples()
        if r.central_utility_month_leads
    }
    # Darsi's urban and rural sections remain distinct. Keep the rural one only.
    aliases.pop("DARSI")
    aliases.update(DARSIRURAL=351, DARSIRURALS=351, PCPALLE=381, PCPALLI=381)
    rows = []
    for page, part in enumerate(text.split("\f"), 1):
        for line in part.splitlines():
            m = re.match(r"^\s*(\d+)\s+(.*)", line)
            if not m:
                continue
            t = m[2].rsplit(None, 4)
            if len(t) != 5:
                continue
            try:
                total, services, load, ag = map(float, t[1:])
            except ValueError:
                continue
            if not (
                0 < total <= 10
                and 1 <= services <= 10000
                and services.is_integer()
                and 0 < load <= 100000
                and 0 <= ag <= total
            ):
                continue
            fields = re.split(r"\s{2,}", t[0].strip())
            if len(fields) != 4:
                continue
            feeder, sub, section, circle = map(norm, fields)
            section = section.removeprefix("SEC")
            if section not in aliases or circle not in {
                "PRAKASAM",
                "ONGOLE",
                "MARKAPURAM",
                "BAPATLA",
                "PALNADU",
                "GUNTUR",
                "NTR",
                "KRISHNA",
                "VIJAYAWADA",
            }:
                continue
            b = aliases[section]
            if b in {351, 353, 357, 372} and circle not in {
                "PRAKASAM",
                "ONGOLE",
                "MARKAPURAM",
            }:
                continue
            feeder = feeder.removeprefix("11KV")
            sub = (
                sub.removeprefix("3311KV").removesuffix("SUBSTATION").removesuffix("SS")
            )
            if len(feeder) < 3 or len(sub) < 3:
                continue
            rows.append(
                {
                    "month": month,
                    "boundary": b,
                    "page": page,
                    "serial": int(m[1]),
                    "section": section,
                    "circle": circle,
                    "key": sub + "|" + feeder,
                    "feeder_mu": total,
                    "services": int(services),
                    "load": load,
                    "ag_mu": ag,
                }
            )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return []
    return (
        frame[~frame.duplicated(["key"], keep=False)]
        .sort_values(["boundary", "key"])
        .to_dict("records")
    )


def verify_period(text, month):
    date = dt.date.fromisoformat(month + "-01")
    title = norm(text[:2200])
    return (
        "AGL" in title
        and "MU" in title
        and bool(
            re.search(
                calendar.month_abbr[date.month].upper()
                + r"[A-Z]{0,6}"
                + str(date.year),
                title,
            )
        )
    )


def report(body, month, *, extractor=extract):
    watch.pdf_report(body, None)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "report.pdf"
        src.write_bytes(body)
        text = subprocess.run(
            ["pdftotext", "-layout", str(src), "-"],
            check=True,
            capture_output=True,
            timeout=90,
        ).stdout.decode()
    if not verify_period(text, month):
        return "review_period_or_scan", []
    rows = extractor(text, month)
    return ("section_leads" if rows else "review_schema"), rows


def daily_reports():
    """Use verified file receipts only. A link or a failed download cannot resolve a target."""
    seen = set()
    for check in watch.history(watch.STORE):
        if check["status"] == "failed" or not check["key"].startswith("monthly-pdf/"):
            continue
        m = re.fullmatch(
            r"https://www\.apcpdcl\.in/apercfreeagl-\d\d/Free-agricultural-sales-data-month-of-([A-Za-z]{3})[A-Za-z]*-(\d\d)(?:-new)?\.pdf",
            check["url"],
            re.IGNORECASE,
        )
        if not m or check["sha256"] in seen:
            continue
        seen.add(check["sha256"])
        month = list(calendar.month_abbr).index(m[1].title())
        yield {
            "month": f"20{m[2]}-{month:02}",
            "url": check["url"],
            "sha256": check["sha256"],
            "first_seen": check["first_seen_utc"],
        }


def collect(archive=None):
    index = pd.read_csv(HERE / "data/local_study/power_sources.csv")
    if not archive:
        index = pd.concat(
            [index[index.status != "retry"], pd.DataFrame(daily_reports())],
            ignore_index=True,
        )
    out = DATA / "power"
    out.mkdir(exist_ok=True, parents=True)
    urls = json.loads((archive / "urls.json").read_bytes()) if archive else {}
    for r in index.itertuples():
        if r.month < "2025-06":
            continue
        if not re.fullmatch(r"\d{4}-\d\d", r.month) or not re.fullmatch(
            "[0-9a-f]{64}", r.sha256
        ):
            raise ValueError("Invalid report identity")
        path = out / (r.month + "-" + r.sha256[:16] + ".json")
        if path.exists():
            continue
        if any(out.glob(r.month + "-*.json")):
            print(
                "::warning::Existing edition changed. Retain the reviewed copy and examine the daily receipt",
                r.month,
            )
            continue
        if not re.fullmatch(
            r"https://www\.apcpdcl\.in/apercfreeagl-\d\d/[a-zA-Z0-9-]+\.pdf", r.url
        ):
            raise ValueError("Check report origin")
        if archive:
            name = urls.get(r.url, r.url.split("month-of-")[-1].removesuffix(".pdf"))
            body = (archive / (name + ".pdf")).read_bytes()
        else:
            body = watch.download(r.url)[0]
        if hashlib.sha256(body).hexdigest() != r.sha256:
            raise ValueError("Report changed, review the version")
        status, rows = report(body, r.month)
        obj = {
            "month": r.month,
            "url": r.url,
            "sha256": r.sha256,
            "source_first_seen": r.first_seen,
            "recorded_utc": now(),
            "status": status,
            "rows": rows,
        }
        print(r.month, status, len(rows))
        if status.startswith("review"):
            print("::warning::Hold electricity report pending table review", r.month)
        with path.open("x") as f:
            f.write(json.dumps(obj, allow_nan=False, separators=(",", ":")) + "\n")


def rows():
    pieces = []
    for file in sorted((DATA / "power").glob("*.json")):
        obj = json.loads(file.read_bytes())
        for row in obj["rows"]:
            pieces.append(dict(**row, receipt=obj["recorded_utc"]))
    return pd.DataFrame(pieces)


def stable_panel(frame):
    """Freeze named groups on a 13-month reference and never change the denominator."""
    early = frame[frame.month.between("2025-06", "2026-06")]
    groups = early.groupby(["boundary", "key"]).agg(
        n=("month", "nunique"), minimum=("services", "min"), maximum=("services", "max")
    )
    group = groups[
        (groups.n == 13) & (groups.maximum <= 1.25 * groups.minimum)
    ].reset_index()
    selected = group[group.groupby("boundary").key.transform("size") >= 3]
    if selected.empty:
        raise ValueError("No comparable groups")
    monitored = frame.merge(selected, on=["boundary", "key"], validate="m:1")
    sizes = selected.groupby("boundary").size()
    if monitored.duplicated(["boundary", "month", "key"]).any():
        raise ValueError("Review duplicate electricity versions")
    monitored["within_range"] = (monitored.services >= 0.8 * monitored.maximum) & (
        monitored.services <= 1.25 * monitored.minimum
    )
    reviewed = monitored.groupby(["month", "boundary"], as_index=False).agg(
        matched_feeders=("key", "size"),
        stable=("within_range", "all"),
        ag_mu=("ag_mu", "sum"),
        services=("services", "sum"),
        power_recorded_utc=("receipt", "max"),
    )
    reviewed["expected_feeders"] = reviewed.boundary.map(sizes)
    ok = reviewed.stable & reviewed.matched_feeders.eq(reviewed.expected_feeders)
    reviewed["ag_kwh_per_service"] = (
        (1e6 * reviewed.ag_mu / reviewed.services).where(ok).round(4)
    )
    reviewed.loc[~ok, ["ag_mu", "services"]] = None
    return selected, reviewed


def with_scans():
    frame = rows()
    manual = pd.read_csv(DATA / "reviewed_scans.csv")
    core = stable_panel(frame)[0]
    focus = core[core.boundary.isin([351, 353, 357, 372])]
    if (
        set(zip(focus.boundary, focus.key)) != set(zip(manual.boundary, manual.key))
        or len(manual) != 26
    ):
        raise ValueError("Review transcription scope")
    matched = []
    for period, code, stub in [
        ("2026-08", "aug", "cb139856fdf4224f"),
        ("2026-09", "sep", "96ce1369bea822b1"),
    ]:
        source = json.loads(
            (DATA / "power" / (period + "-" + stub + ".json")).read_bytes()
        )
        if (
            source["status"] != "review_period_or_scan"
            or manual.duplicated([code + "_page", code + "_row"]).any()
        ):
            raise ValueError("Check scanned edition")
        x = manual[["boundary", "key"]].copy()
        for to, fr in [
            ("page", "page"),
            ("serial", "row"),
            ("feeder_mu", "input_mu"),
            ("services", "services"),
            ("ag_mu", "ag_mu"),
        ]:
            x[to] = manual[code + "_" + fr]
        if not (x.ag_mu.ge(0) & x.ag_mu.le(x.feeder_mu) & x.services.gt(0)).all():
            raise ValueError("Check transcription")
        matched.append(x.assign(month=period, receipt=source["recorded_utc"]))
    return pd.concat([frame, *matched], ignore_index=True)


if __name__ == "__main__":
    collect()
