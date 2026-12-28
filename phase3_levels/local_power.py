"""Collect public APCPDCL reports. Only derive within-row ratios of like-unit columns."""

import argparse
import calendar
import hashlib
from datetime import date
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.error
from urllib.parse import urljoin
import pandas as pd
from local_inputs import DATA
from local_telemetry import fetch
from build_nwdp import norm

HOST = "https://www.apcpdcl.in/"
MONTHS = {v.upper()[:3]: i for i, v in enumerate(calendar.month_name) if i}
CIRCLES = {
    "ONGOLE",
    "PRAKASAM",
    "GUNTUR",
    "BAPATLA",
    "CRDA",
    "PALNADU",
    "NTR",
    "KRISHNA",
    "VIJAYAWADA",
    "MARKAPURAM",
}
DISTRICTS = CIRCLES | {"ELURU"}
POWER = DATA / "power.csv"
ARCHIVE = DATA / "power_sources.csv"


def lookup():
    places = pd.read_csv(DATA / "aquifers.csv")
    subset = places[places.mandal_id.str.split("-").str[3].str.upper().isin(DISTRICTS)]
    codes = subset.mandal.map(norm)
    mapping = dict(
        zip(codes[~codes.duplicated(False)], subset.boundary[~codes.duplicated(False)])
    )
    if mapping.get("PEDACHERLOPALLE") != 381:
        raise ValueError("Review renamed electrical section")
    return dict(mapping, PCPALLI=381, PCPALLE=381)


def discover(html):
    rows = {}
    for link in re.findall(
        r"""href=["'](apercfreeagl-\d{2}/Free-agricultural-sales-data-month-of-[a-zA-Z0-9-]+\.pdf)["']""",
        html,
        re.I,
    ):
        match = re.search(r"month-of-([A-Za-z]+)-(\d\d)(?:-new)?\.pdf$", link, re.I)
        if not match:
            continue
        month = MONTHS.get(match[1][:3].upper())
        if month:
            key = f"20{match[2]}-{month:02}"
            # The FY26 index currently points August and September at a nonexistent FY25 path.
            if key in ("2026-08", "2026-09"):
                link = link.replace("apercfreeagl-25/", "apercfreeagl-26/")
            rows[key] = urljoin(HOST, link)
    return rows


def extract(text, month, mapping):
    """Ignore totals, rows with ambiguous layout, other table types and duplicate feeder IDs."""
    rows = []
    modern = month >= "2025-04"
    for page, part in enumerate(text.split("\f"), 1):
        for line in part.splitlines():
            a = line.strip()
            if not re.match(r"^\d{1,4}\s", a):
                continue
            t = a.split()
            if len(t) < 9:
                continue
            try:
                total, ag = float(t[-4]), float(t[-1])
                if not (0 < total <= (10 if modern else 10000000) and 0 <= ag <= total):
                    continue
                if modern:
                    services, load = float(t[-3]), float(t[-2])
                    if not (1 <= services <= 10000 and 0 < load <= 100000):
                        continue
            except ValueError:
                continue
            pieces = re.split(r"\s{2,}", a.rsplit(None, 4)[0].strip())
            if not modern:
                code = re.search(r"\b(30[123]\d{9})\b", a)
                if not code:
                    continue
                prefix = re.split(
                    r"\s{2,}",
                    re.split(r"\b(?:33/11|11\s*KV|30[123]\d{9})", a, 1, flags=re.I)[
                        0
                    ].strip(),
                )
                if len(prefix) < 4:
                    continue
                if 0 < ag < 1 or total < 1:
                    continue
                if prefix[-1].upper().endswith((" SUB", " SS", " S/S")):
                    prefix.pop()
                if len(prefix) < 4:
                    continue
                section, feeder = prefix[-1], code[1]
            elif norm(pieces[-1]) in CIRCLES and len(pieces) >= 4:
                section = pieces[-2]
                feeder = norm(
                    re.sub(r"^\d+\s+", "", a.rsplit(None, 4)[0]).rsplit(section, 1)[0]
                )
            elif (
                month in ("2025-04", "2025-05")
                and len(pieces) >= 4
                and re.search(r"33/11", pieces[-2])
            ):
                section = pieces[-3]
                feeder = norm(" ".join(pieces[-2:]))
            else:
                continue
            section = norm(section).removeprefix("SEC")
            if section not in mapping or len(feeder) < 6:
                continue
            rows.append(
                dict(
                    boundary=mapping[section],
                    page=page,
                    feeder=feeder,
                    total=total,
                    ag=ag,
                )
            )
    if not rows:
        return pd.DataFrame()
    feeds = pd.DataFrame(rows)
    feeds = feeds[~feeds.duplicated(["boundary", "feeder"], False)]
    sums = feeds.groupby("boundary", as_index=False).agg(
        feeders=("feeder", "size"), free=("ag", "sum"), energy=("total", "sum")
    )
    sums = sums[sums.feeders >= 3].copy()
    sums["free_share"] = sums.free / sums.energy
    sums["month"] = month
    return sums[["month", "boundary", "feeders", "free_share"]]


def cache_pdf(url, tmp):
    path = tmp / "public.pdf"
    fetch(url, path, 45_000_000)
    if not path.read_bytes().startswith(b"%PDF"):
        raise ValueError("Missing PDF")
    dest = tmp / "layout.txt"
    subprocess.run(
        ["pdftotext", "-layout", str(path), str(dest)],
        capture_output=True,
        check=True,
        timeout=90,
    )
    return dest.read_text(), hashlib.sha256(path.read_bytes()).hexdigest()


def collect(folder=None):
    mapping = lookup()
    online = folder is None
    today = date.today().isoformat()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if online:
            # Keep indexes covering the active two financial years.
            yr = date.today().year - int(date.today().month < 4)
            years = [yr - 1, yr]
            html = ""
            for yr in years:
                path = tmp / "index"
                fetch(HOST + f"agl-sales-report-FY-{yr % 100:02}.php", path, 3_000_000)
                html += path.read_text(errors="replace")
        else:
            html = "".join(
                p.read_text(errors="replace")
                for p in sorted(folder.glob("index*.html"))
            )
        links = discover(html)
        if not links:
            raise ValueError("No public monthly links, retaining archive")
        old = (
            pd.read_csv(ARCHIVE).set_index("month").to_dict("index")
            if ARCHIVE.exists()
            else {}
        )
        data = [pd.read_csv(POWER)] if POWER.exists() else []
        additions = 0
        for month, url in sorted(links.items()):
            if month >= today[:7]:
                continue
            if month in old and (
                old[month]["status"] == "accepted"
                or old[month]["url"] == url
                and old[month]["status"] == "review"
            ):
                continue
            digest = ""
            status = "review"
            count = 0
            try:
                if online:
                    text, digest = cache_pdf(url, tmp)
                else:
                    path = folder / (url.split("month-of-")[1].split(".")[0] + ".pdf")
                    if not path.exists():
                        continue
                    text = path.with_suffix(".txt").read_text()
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                parsed = extract(text, month, mapping)
                if len(parsed) >= 10:
                    count = len(parsed)
                    status = "accepted"
                    data.append(parsed)
                    additions += 1
            except (
                OSError,
                urllib.error.URLError,
                ValueError,
                subprocess.SubprocessError,
            ) as exc:
                print(month, type(exc).__name__)
                status = "retry"
            if month not in old or old[month]["status"] != status:
                old[month] = dict(
                    url=url,
                    sha256=digest,
                    first_seen=today,
                    status=status,
                    matched=count,
                )
        if not data:
            raise ValueError("No usable monthly reports")
        x = pd.concat(data, ignore_index=True).sort_values(["month", "boundary"])
        if (
            x.duplicated(["boundary", "month"]).any()
            or not x.free_share.between(0, 1).all()
        ):
            raise ValueError("Unsafe merge")
        log = (
            pd.DataFrame.from_dict(old, orient="index")
            .rename_axis("month")
            .sort_index()
        )
        for df, path in [(x, POWER), (log.reset_index(), ARCHIVE)]:
            partial = path.with_suffix(".partial")
            df.to_csv(partial, index=False, float_format="%.8f")
            partial.replace(path)
        print(
            "added",
            additions,
            "rows",
            len(x),
            "boundaries",
            x.boundary.nunique(),
            "usable through",
            x.month.max(),
        )
        if online and (log.status == "retry").any():
            raise RuntimeError("Report unavailable, previous good months retained")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    if args.online or args.folder:
        collect(args.folder)
