"""Dated CGWB-derived seasonal observations. Retrospective use only, never merge into AP data."""

import argparse
import hashlib
import json
import ssl
import urllib.request
from pathlib import Path

import certifi
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

import remote_cgwb as rc
from build_levels_engine import aquifer_of
from hard_rock_trial import OUT, ROOT

SOURCES = json.loads((ROOT / "phase3_levels/data/cgwb_seasonal_sources.json").read_bytes())
CACHE = ROOT / "data/raw/cgwb_seasons"
XY = ["lat", "lon"]


def source(folder, name, download):
    path = folder / name
    meta = SOURCES["files"][name]
    if not path.exists() and download:
        folder.mkdir(exist_ok=True, parents=True)
        with urllib.request.urlopen(
            meta["url"], context=ssl.create_default_context(cafile=certifi.where()), timeout=120
        ) as res:
            data = res.read(meta["bytes"] + 1)
        if len(data) != meta["bytes"] or hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise ValueError("Unexpected CGWB edition")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
        raise ValueError("CGWB source digest mismatch")
    d = pd.read_csv(path)
    if list(d) != ["LATITUDE", "LONGITUDE", "DATE", "WELL_DEPTH"]:
        raise ValueError("Unknown seasonal schema")
    d.columns = XY + ["date", "level"]
    d["date"] = pd.to_datetime(d.date, format="%d-%m-%y", cache=True)
    d = d[d.lat.between(12, 21) & d.lon.between(76, 86)].copy()
    d["file"] = name
    return d


def overlap(d):
    # Unique coordinates in each month. Origins and records are deliberately kept separate.
    old = pd.read_csv(rc.cg.CGWB)
    old["month"] = old.date.str[:7]
    old = old[old.level_mbgl.between(0, 60, inclusive="neither")].copy()
    keys = XY + ["month"]
    for v in (old, d):
        v[XY] = v[XY].round(5)
    both = d[~d.duplicated(keys, False)].merge(old[~old.duplicated(keys, False)], on=keys, validate="1:1")
    e = abs(both.level_mbgl - both.level).round(6)  # include exact 5 cm ties
    passed = len(e) >= 100 and (e <= 0.05).mean() >= 0.8
    return dict(
        eligibleForLinkage=bool(passed),
        byYear={
            k: dict(n=len(v), medianAbsM=round(float(v.median()), 4), within5cm=int((v <= 0.05).sum()))
            for k, v in e.groupby(both.month.str[:4])
        },
        recent={
            k: dict(n=len(v), within5cm=int((v <= 0.05).sum()))
            for k, v in e[both.year >= 2022].groupby(both.month)
        },
        pairs=len(e),
        within5cm=int((e <= 0.05).sum()),
        medianAbsM=round(float(e.median()), 4),
        overHalfMetre=int((e > 0.5).sum()),
    )


def assemble(folder, monthly, download=False):
    ids, _, polygons = rc.nw.geography()
    t = shapely.STRtree(polygons)
    d = pd.concat([source(folder, file, download) for file in SOURCES["files"]], ignore_index=True)
    d["month"] = d.date.dt.strftime("%Y-%m")
    d["year"] = d.date.dt.year
    coordinates = d[XY].drop_duplicates().reset_index(drop=True)
    idx, boundaries = t.query(shapely.points(coordinates.lon, coordinates.lat), predicate="within")
    geo = coordinates.iloc[idx].assign(boundary=boundaries)
    inside = d.merge(geo[~geo.index.duplicated(False)], on=XY, validate="m:1")
    report = dict(
        status="standalone_only",
        doi=SOURCES["doi"],
        geographicRows=len(inside),
        lastMonth=inside.groupby("file").month.max().to_dict(),
        recentCounts={k: len(v) for k, v in inside[inside.month > "2023-08"].groupby("month")},
    )
    # Unique exact coordinate (no proximity join) in the published season.
    dup = inside.duplicated(XY + ["year", "file"], keep=False)
    valid = inside.level.between(0, 60, inclusive="neither")
    clean = inside[~dup & valid].copy()
    report.update(
        duplicateRows=int(dup.sum()),
        outsideRange=int((~valid).sum()),
        usable=len(clean),
        overlap=overlap(clean.copy()),
    )
    state = (
        pd.read_csv(monthly, encoding="latin1", usecols=["Latitude", "Longitude"]).dropna().drop_duplicates()
    )
    sensors = json.loads((ROOT / "phase3_levels/data/sensor_station_daily.json").read_bytes())["stations"]
    tree = cKDTree(
        rc.xyz(np.vstack([state[["Latitude", "Longitude"]].to_numpy(), [r[1:3] for r in sensors]]))
    )
    dist, _ = tree.query(rc.xyz(clean[XY].to_numpy()))
    clean["metres"] = 2 * 6371008.8 * np.arcsin(dist / 2)
    clean["district"] = clean.boundary.map({i: r["districtName"] for i, r in enumerate(ids)})
    clean["aquifer"] = clean.district.map(lambda x: aquifer_of(x)[0])
    clean["site"] = clean.groupby(XY, sort=True).ngroup()
    report["usableByMonth"] = {
        k: dict(rows=len(v), mandals=v.boundary.nunique(), separated=int((v.metres > 250).sum()))
        for k, v in clean[clean.month > "2023-08"].groupby("month")
    }
    return clean, report


def pairs(d, first=1, last=5):
    cols = ["site", "boundary", "year"]
    a = d[d.date.dt.month == first].rename(columns={"level": "start"})
    b = d[d.date.dt.month == last].rename(columns={"level": "end"})
    paired = a.merge(b[cols + ["end"]], on=cols, validate="1:1")
    paired["change"] = paired.end - paired.start
    paired["window"] = "jan_may"
    paired["station_code"] = paired.site
    paired["well_type"] = "unreported"
    return paired


def run(folder, monthly, download=False):
    clean, report = assemble(folder, rc.nw.checked_file(monthly, "monthly.csv", False), download)
    OUT.mkdir(exist_ok=True, parents=True)
    clean.to_csv(OUT / "seasonal.csv", index=False)
    (ROOT / "reports/cgwb_seasonal.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=CACHE)
    parser.add_argument("--monthly", type=Path, default=rc.nw.CACHE)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.monthly, args.download)
