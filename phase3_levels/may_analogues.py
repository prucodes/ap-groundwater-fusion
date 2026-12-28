"""Pre-2024 seasonal histories, independent of recent AP and CGWB telemetry."""

from pathlib import Path
import argparse
import gzip
import hashlib
import json
import netCDF4 as nc
import numpy as np
import pandas as pd
import shapely as sh
from scipy.spatial.distance import cdist
from scipy.spatial import cKDTree
import build_nwdp as nw
from may_weather import STORE, GZIP
from may_horizon import weather, period, alerts, KEY

WELLS = "https://raw.githubusercontent.com/craigdsouza/cgwb/caebf7e8dd2a099af52cd91a2828fd860914b2e3/data/CGWB_data_wide.csv"
GPCC = "https://opendata.dwd.de/climate_environment/GPCC/full_data_monthly_v2022/10/"
CHECKS = [
    "bc7bb46250ac7068713e645515367448",
    "3dba119dc7337c195e0c92280f83215b",
    "8aeaf7943c242b18942b3e580f27fb8b",
]


def reduce_data(folder):
    a = folder / "wide.csv"
    if (
        hashlib.sha256(a.read_bytes()).hexdigest()
        != "9c229185fb0153cbf0074ca65842622724866089097f33f3e8e64ac4fd65c14d"
    ):
        raise ValueError("Check April 2021 source")
    records = pd.read_csv(a)
    ap = records[records.STATE == "AP"].copy()
    if ap.WLCODE.duplicated().any():
        raise ValueError("Unstable historical well IDs")
    ids, _, areas = nw.geography()
    indexes, boundaries = sh.STRtree(areas).query(
        sh.points(ap.LON, ap.LAT), predicate="within"
    )
    sites = ap.iloc[indexes].assign(boundary=boundaries)
    sites = sites[~sites.index.duplicated(False)].copy()
    sites["type"] = sites.SITE_TYPE.map(
        {"Bore Well": "bore", "Tube Well": "bore", "Dug Well": "dug"}
    )
    rows = []
    for y in range(1996, 2017):
        pairs = sites.assign(year=y, start=sites[f"May {y}"], end=sites[f"Aug {y}"])
        pairs = pairs[
            pairs.start.between(0, 60, inclusive="neither")
            & pairs.end.between(0, 60, inclusive="neither")
        ]
        rows.append(pairs[["boundary", "LAT", "LON", "year", "type", "start", "end"]])
    z = pd.concat(rows, ignore_index=True).dropna()
    z["delta"] = z.end - z.start
    # One vote per coordinate and construction class, then one per mandal, class and year.
    site = z.groupby(["year", "boundary", "type", "LAT", "LON"], as_index=False)[
        ["start", "end", "delta"]
    ].median()
    hist = site.groupby(["year", "boundary", "type"], as_index=False).agg(
        depth=("end", "median"), change=("delta", "median"), sites=("end", "size")
    )
    centers = np.array([(a.centroid.y, a.centroid.x) for a in areas])
    rain = []
    files = []
    for start, checksum in zip([1991, 2001, 2011], CHECKS, strict=True):
        filename = f"full_data_monthly_v2022_{start}_{start + 9}_10.nc.gz"
        path = folder / filename
        content = path.read_bytes()
        if hashlib.md5(content, usedforsecurity=False).hexdigest() != checksum:
            raise ValueError("GPCC V2022 reference differs")
        files.append(
            dict(file=GPCC + filename, sha256=hashlib.sha256(content).hexdigest())
        )
        with nc.Dataset("gpcc", memory=gzip.decompress(content)) as d:
            time = nc.num2date(d["time"][:], d["time"].units)
            if d["precip"].units != "mm/month" or "2022" not in d.history:
                raise ValueError("Review release or units")
            lat = d["lat"][:].data
            lon = d["lon"][:].data
            x, y = np.meshgrid(lon, lat)
            for yr in range(start, start + 10):
                idx = [
                    j
                    for j, v in enumerate(time)
                    if v.year == yr and v.month in (6, 7, 8)
                ]
                if len(idx) != 3:
                    raise ValueError("Incomplete JJA")
                mm = d["precip"][idx].filled(np.nan).sum(axis=0)
                ok = np.isfinite(mm) & (mm >= 0)
                dist, i = cKDTree(np.c_[y[ok], x[ok]]).query(centers)
                if dist.max() > 1.5:
                    raise ValueError("Too far from historical rain grid")
                rain.append(
                    pd.DataFrame(
                        {
                            "boundary": np.arange(len(areas)),
                            "year": yr,
                            "jja": mm[ok][i],
                        }
                    )
                )
    wx = pd.concat(rain, ignore_index=True)
    wx["normal"] = wx.groupby("boundary").jja.transform("mean")
    wx["anomaly"] = wx.jja - wx.normal
    out = hist.merge(wx, on=["year", "boundary"], validate="m:1")
    out.to_csv(
        STORE / "historical_pairs.csv.gz",
        index=False,
        float_format="%.7f",
        compression=GZIP,
    )
    summary = {
        "source": WELLS,
        "wells_sha256": hashlib.sha256(a.read_bytes()).hexdigest(),
        "rain": files,
        "raw_ap_wells": len(ap),
        "paired_ids": len(z),
        "site_year_classes": len(site),
        "paired_group_years": len(out),
        "covered_mandals": int(out.boundary.nunique()),
        "paired_years": sorted(out.year.unique().tolist()),
    }
    (STORE / "historical_sources.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(
        summary["paired_group_years"],
        summary["covered_mandals"],
        summary["paired_years"],
    )


def weighted_median(weights, value):
    ix = np.argsort(value)
    b = weights[:, ix].cumsum(axis=1)
    return value[ix][(b >= 0.5 * b[:, -1:]).argmax(axis=1)]


def predict_analogues(hist, wx, points, well_type):
    """One forecast per geography. No current well or target labels supplied."""
    if hist.year.max() > 2016:
        raise ValueError("Expected a frozen historical reference")
    x = hist[hist.type == well_type].copy()
    d = cdist(points, points[x.boundary.to_numpy()])
    kernels = np.exp(-0.5 * (d / 45) ** 2)
    change = x.change.to_numpy()
    depth = x.depth.to_numpy()
    sigma = 125.0

    def conditional(anomaly):
        w = kernels * np.exp(
            -0.5 * ((x.anomaly.to_numpy()[None, :] - anomaly[:, None]) / sigma) ** 2
        )
        return (
            weighted_median(w, change),
            weighted_median(w, depth),
            (w @ (change >= 2)) / w.sum(axis=1),
        )

    neutral = conditional(np.zeros(len(points)))[0]
    rows = []
    for cut, g in wx.groupby("t"):
        g = g.sort_values("boundary")
        if not np.array_equal(g.boundary, np.arange(len(points))):
            raise ValueError("Missing boundary")
        movement, level, risk = conditional(g.rain_anomaly_mm.to_numpy())
        data = g[KEY].copy()
        data["neutral"] = neutral
        data["model"] = movement
        data["risk"] = risk
        data["predicted_depth"] = level
        data["stress_increment"] = movement - neutral
        rows.append(alerts(data))
    return pd.concat(rows, ignore_index=True)


def issued():
    hist = pd.read_csv(STORE / "historical_pairs.csv.gz")
    wx = weather()
    wx = wx[wx.t.isin([period(f"{yr}-05") for yr in (2024, 2025, 2026)])]
    areas = nw.geography()[2]
    # Regional distances on a local tangent plane, kilometres.
    points = np.array(
        [
            (p.centroid.x * 111.2 * np.cos(np.deg2rad(16)), p.centroid.y * 111.2)
            for p in areas
        ]
    )
    return {kind: predict_analogues(hist, wx, points, kind) for kind in ("bore", "dug")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    reduce_data(parser.parse_args().source)
