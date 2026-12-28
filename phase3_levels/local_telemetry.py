"""Screen CGWB six-hourly AP data independently. Refresh is atomic and research only."""

import argparse
from pathlib import Path
import ssl
import tempfile
import urllib.request
import certifi
import numpy as np
import pandas as pd
import shapely as sh
from scipy.spatial import cKDTree
import build_nwdp as nw
from local_inputs import RAW, DATA
from remote_cgwb import xyz

URLS = {
    "cg21.csv": "https://nwdp.nwic.gov.in/dataset/3782ba15-9b12-46a8-ae44-410b1f84020e/resource/874ad66b-5cef-4dc4-b45e-a044df28dab8/download/gwl_tel_6_hourly_cgwb_ap_2021_2025.csv",
    "cg26.csv": "https://nwdp.nwic.gov.in/dataset/3782ba15-9b12-46a8-ae44-410b1f84020e/resource/1c162dd4-5376-412a-bcaa-135eecdece94/download/gwl_tel_6_hourly_cgwb_ap_2026_2030.csv",
}
XY = ["lat", "lon"]
MN = ["site", "month"]
KEY = ["lat", "lon", "month"]


def fetch(url, path, limit=200_000_000):
    with (
        urllib.request.urlopen(
            url, timeout=100, context=ssl.create_default_context(cafile=certifi.where())
        ) as stream,
        path.open("wb") as out,
    ):
        while block := stream.read(1048576):
            if out.tell() + len(block) > limit:
                raise ValueError("Unexpected size")
            out.write(block)
        if (
            stream.headers.get("Content-Length")
            and int(stream.headers["Content-Length"]) != out.tell()
        ):
            raise ValueError("Short read")


def read(folder, *, through_day=None, names=None):
    frames = []
    for name in URLS if names is None else names:
        for z in pd.read_csv(
            folder / name,
            low_memory=False,
            usecols=[1, 2, 4, 16, 17, 19, 20],
            chunksize=250000,
            encoding="latin1",
        ):
            if (
                list(z.columns[:6])
                != [
                    "Station",
                    "Agency",
                    "State",
                    "Latitude",
                    "Longitude",
                    "Data Acquisition Time",
                ]
                or "6 Hourly (meter)" not in z.columns[-1]
            ):
                raise ValueError("Review changed telemetry schema")
            z.columns = ["label", "agency", "state", "lat", "lon", "time", "raw"]
            if not (z.state.eq("Andhra Pradesh").all() and z.agency.eq("CGWB").all()):
                raise ValueError("Unexpected source")
            z["time"] = pd.to_datetime(z.time, format="%d-%m-%Y %H:%M")
            z["raw"] = pd.to_numeric(z.raw, errors="coerce")
            frames.append(z[["label", "lat", "lon", "time", "raw"]])
    a = pd.concat(frames, ignore_index=True)
    if a[XY + ["label", "time"]].isna().any().any() or a.time.max() > pd.Timestamp.now(
        tz="Asia/Kolkata"
    ).tz_localize(None) + pd.Timedelta(days=1):
        raise ValueError("Invalid coordinates, station or timestamp")
    a["site"] = a.groupby(XY, sort=True).ngroup()
    points = a[["label", "lat", "lon", "site"]].drop_duplicates()
    points = points[~points.site.duplicated(False)]
    areas = nw.geography()[2]
    ix, b = sh.STRtree(areas).query(
        sh.points(points.lon, points.lat), predicate="within"
    )
    p = points.iloc[ix].assign(boundary=b)
    p = p[~p.index.duplicated(False)].copy()
    ref = pd.read_csv(DATA / "reference_xy.csv")[XY].to_numpy()
    dist, _ = cKDTree(xyz(ref)).query(xyz(p[XY].to_numpy()))
    p["distance_m"] = 2 * 6371008.8 * np.arcsin(dist / 2)
    return describe(
        a[a.site.isin(p.site)][["site", "time", "raw"]], p, through_day=through_day
    )


def describe(a, p, *, through_day=None):
    unique = a.drop_duplicates(["site", "time", "raw"])
    conflict = unique.duplicated(["site", "time"], keep=False)
    x = unique.loc[~conflict].sort_values(["site", "time"]).copy()
    x["date"] = x.time.dt.floor("D")
    x["month"] = x.time.dt.strftime("%Y-%m")
    x["v"] = (-x.raw).where((-x.raw).between(0, 60, inclusive="neither"))
    x["one"] = x.raw.eq(1)
    x["flat"] = x.raw.eq(x.raw.shift()) & x.site.eq(x.site.shift())
    raw_window = x if through_day is None else x[x.date.dt.day <= through_day]
    agg = raw_window.groupby(MN, as_index=False).agg(
        n=("raw", "size"),
        valid=("v", "count"),
        distinct=("v", "nunique"),
        ones=("one", "sum"),
        flat=("flat", "sum"),
        lo=("raw", "min"),
        hi=("raw", "max"),
        first=("time", "min"),
        last=("time", "max"),
    )
    q = x.groupby(["site", "month", "date"], as_index=False).agg(
        n=("raw", "size"),
        raw=("raw", "median"),
        daily_valid=("v", "count"),
        dep=("v", "median"),
        high=("v", "max"),
        low=("v", "min"),
    )
    q["swing"] = q.high - q.low
    u = q.dropna(subset=["dep"]).copy()
    g = u.groupby("site")
    u["gap"] = g.date.diff().dt.days
    u["jump"] = g.dep.diff().abs().where(u.gap == 1)
    # Prior month-end readings precede the cutoff. Use them for gap detection
    # so that censoring day 25 onward never creates an artificial next-month gap.
    if through_day is not None:
        u = u[u.date.dt.day <= through_day]
        q = q[q.date.dt.day <= through_day]
    measures = u.groupby(MN, as_index=False).agg(
        days=("date", "size"),
        median_m=("dep", "median"),
        max_range=("swing", "max"),
        max_gap=("gap", "max"),
        jump=("jump", "max"),
    )
    m = agg.merge(measures, on=MN, how="left").merge(p, on="site", validate="m:1")
    # A gap across a month boundary belongs to the month in which observations resumed.
    problems = {
        "few_days": m.days.fillna(0) < 20,
        "sparse": m.valid < 3 * (through_day or m["first"].dt.days_in_month),
        "sign_or_range": m.valid < 0.95 * m.n,
        "flat": m.distinct < 5,
        "gap": m.max_gap > 7,
        "intraday": m.max_range > 5,
        "step": m.jump > 5,
    }
    m["hold"] = [
        "|".join(k for k, v in zip(problems, row) if v)
        for row in np.column_stack(list(problems.values()))
    ]
    m["ok"] = m.hold.eq("")
    return m.merge(recent(q, through_day), on=MN, how="left", validate="1:1")


def recent(days, through_day=None):
    """Attach within-month statistics only. No next-month interpolation."""
    q = days[days.daily_valid >= 3].copy()
    remaining = (through_day or q.date.dt.days_in_month) - q.date.dt.day
    for col, mask in [
        ("end7", remaining.lt(7)),
        ("prior7", remaining.between(7, 13)),
        ("end14", remaining.lt(14)),
        ("first7", q.date.dt.day.le(7)),
    ]:
        q[col] = q.dep.where(mask)
    z = q.groupby(MN, as_index=False).agg(
        end7=("end7", "median"),
        prior7=("prior7", "median"),
        end14=("end14", "median"),
        first7=("first7", "median"),
        recent_days=("end7", "count"),
        spread7=("end7", "std"),
        swing=("swing", "median"),
        variability=("dep", "std"),
    )
    z.loc[z.recent_days < 5, ["end7", "spread7"]] = np.nan
    return z


def publish(m, path):
    m = m.drop(columns="site").sort_values(KEY)
    if m.duplicated(KEY).any() or m.ok.sum() < 7000:
        raise ValueError("Missing or ambiguous telemetry")
    if path.exists():
        old = pd.read_csv(path, parse_dates=["last"])
        if (
            m["last"].max() < old["last"].max()
            or not pd.MultiIndex.from_frame(old[KEY])
            .isin(pd.MultiIndex.from_frame(m[KEY]))
            .all()
        ):
            raise ValueError("Incomplete replacement, preserving existing archive")
    temp = path.with_suffix(".partial")
    m.to_csv(
        temp,
        index=False,
        float_format="%.9f",
        compression={"method": "gzip", "mtime": 0},
    )
    temp.replace(path)
    print(len(m), int(m.ok.sum()), m["last"].max())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory) if args.online else RAW
        if args.online:
            for name, url in URLS.items():
                fetch(url, folder / name)
        publish(read(folder), DATA / "cg_months.csv.gz")
