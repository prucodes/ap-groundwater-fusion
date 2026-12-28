"""Reconcile official annual estimates and historical area tables, never invent monthly volumes."""

import argparse
import hashlib
import json
import re
import ssl
import subprocess
import urllib.request
from pathlib import Path

import certifi
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/raw/water_use"
OUT = ROOT / "data/raw/experiments/mandal_trial/rock"
SOURCES = {
    "gw2025": (
        "https://www.jalshakti-dowr.gov.in/static/uploads/2025/11/711d8d476bbf498cd90f8038e7371227.pdf",
        "f2453ccf635761707926610e5d96300ae0ab1abf748a860bc3b3a998a32f7b8a",
        173,
        173,
    ),
    "anant": (
        "https://cdn.s3waas.gov.in/s333e8075e9970de0cfea955afd4644bb2/uploads/2022/04/2022040612.pdf",
        "be06835c75be6a5df6a6ffbf9cac6d4393ec6b2030810c964e25e006dbd4f582",
        111,
        113,
    ),
    "irr": (
        "https://cdn.s3waas.gov.in/s39c82c7143c102b71c593d98d96093fde/uploads/2024/08/2024080169.pdf",
        "a07068e46e4e07d509dd816f48e674a1170d92224b33510b653044cba5a7eb7c",
        126,
        128,
    ),
}
SOURCES_HA = ["canal", "tank", "tubewell", "dug", "lift", "other", "gross"]


def pages(folder, name, download):
    url, digest, a, b = SOURCES[name]
    path = folder / (name + ".pdf")
    if download and not path.exists():
        folder.mkdir(exist_ok=True, parents=True)
        with urllib.request.urlopen(
            url, timeout=90, context=ssl.create_default_context(cafile=certifi.where())
        ) as res:
            payload = res.read()
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError("Unexpected source edition")
        path.write_bytes(payload)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Wrong PDF source")
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(a), "-l", str(b), str(path), "-"], text=True
    )
    return [s for s in text.split("\f") if s.strip()]


def numbered(s):
    return [r.split() for r in s.splitlines() if re.match(r"^\s*\d+\s+[A-Za-z]", r)]


def district(s):
    rows = numbered(s)
    if [int(r[0]) for r in rows] != list(range(1, 27)):
        raise ValueError("District coverage changed")
    result = []
    for row in rows:
        values = list(map(float, row[-14:]))
        d = " ".join(row[1:-14])
        resource, irrigation, industry, domestic, total = values[6:11]
        # Components in this edition differ from printed totals by up to 0.64 ha-m.
        # Preserve the residual and verify all printed column totals independently.
        residual = round(irrigation + industry + domestic - total, 2)
        if abs(residual) > 0.64 or abs(100 * total / resource - values[-1]) > 0.02 or min(values) < 0:
            raise ValueError("Annual extraction total mismatch for " + d)
        result.append(
            dict(
                district=d,
                assessmentYear=2025,
                extractableHaM=resource,
                irrigationHaM=irrigation,
                industryHaM=industry,
                domesticHaM=domestic,
                totalHaM=total,
                componentGapHaM=residual,
                stagePct=values[-1],
            )
        )
    x = pd.DataFrame(result)
    for k, control in [
        ("irrigationHaM", 675681.08),
        ("industryHaM", 13788.93),
        ("domesticHaM", 98916.24),
        ("totalHaM", 788386.80),
        ("extractableHaM", 2502366.50),
    ]:
        if abs(x[k].sum() - control) > 0.005:
            raise ValueError("Annual control failed for " + k)
    return x


def areas(pages, anant):
    count = 34 if anant else 38
    district = "Ananthapuramu" if anant else "SPS Nellore"
    year = "2019-20" if anant else "2023-24"
    tables = []
    if len(pages) != 3:
        raise ValueError("Missing handbook pages")
    for page, n in zip(pages, [9, 9, 9] if anant else [6, 9, 6]):
        records = numbered(page)
        totals = [r for r in page.splitlines() if re.match(r"^\s*(Grand Total|TOTAL)\s+\d", r)]
        if len(totals) != 1 or year not in page or [int(r[0]) for r in records] != list(range(1, count + 1)):
            raise ValueError("Irrigation controls missing")
        numbers = [list(map(int, r[-n:])) for r in records]
        if [sum(col) for col in zip(*numbers)] != list(map(int, totals[0].split()[-n:])):
            raise ValueError("Area totals mismatch")
        names = [" ".join(r[:-n]) for r in records]
        if tables and tables[0][0] != names:
            raise ValueError("Mandal rows changed between pages")
        tables.append((names, numbers))
    rows = []
    for i in range(count):
        name = tables[0][0][i].split()
        if anant:
            mandal = " ".join(name[2:]).replace("(SC) ", "")
        else:
            mandal = " ".join(name[4:] if len(name) == 6 else name[3:])
        counts = sum([table[1][i] for table in tables], [])[:21]
        if len(counts) != 21 or any(a + b != c for a, b, c in zip(counts[::3], counts[1::3], counts[2::3])):
            raise ValueError("Inconsistent seasonal totals")
        for j, season in enumerate(["Kharif", "Rabi", "Annual"]):
            items = counts[j::3]
            if sum(items[:-1]) != items[-1] or min(items) < 0:
                raise ValueError("Gross area does not reconcile")
            rows.append(
                dict(
                    sourceDistrict=district,
                    year=year,
                    sourceNumber=i + 1,
                    mandal=mandal,
                    season=season,
                    **dict(zip(SOURCES_HA, items)),
                )
            )
    return pd.DataFrame(rows)


def run(folder, download):
    d = district(pages(folder, "gw2025", download)[0])
    tables = [areas(pages(folder, name, download), name == "anant") for name in ["anant", "irr"]]
    a = pd.concat(tables, ignore_index=True)
    OUT.mkdir(exist_ok=True, parents=True)
    d.to_csv(OUT / "extraction_2025.csv", index=False)
    a.to_csv(OUT / "irrigation_areas.csv", index=False)
    result = dict(
        scope="Historical context only. No monthly pumping or metered deliveries.",
        sources=SOURCES,
        annual2025=dict(
            districts=len(d),
            maximumComponentGapHaM=float(d.componentGapHaM.abs().max()),
            totalHaM=788386.8,
            irrigationHaM=675681.08,
            stagePct=31.51,
        ),
        grossAreaHa={
            k: dict(year=x.year.iloc[0], rows=len(x), **{s: int(x[s].sum()) for s in SOURCES_HA})
            for k, x in a[a.season == "Annual"].groupby("sourceDistrict")
        },
    )
    (ROOT / "reports/water_use_evidence.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["grossAreaHa"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=CACHE)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.download)
