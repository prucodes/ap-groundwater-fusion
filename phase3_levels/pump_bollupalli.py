"""Forensic snapshot. Fixed at 28 Dec 2026. Re-run with the original NWDP archives only."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from evidence_monitor import LAT, LON, ROOT, STATION
from pump_cycles import checks

DATA = ROOT.parents[1]


def rainfall():
    results = []
    for product, parts in [("CHIRPS", ["_chirps_archive", "_chirps"]), ("POWER", [""])]:
        a = pd.concat(
            [pd.read_csv(DATA / ("mandal_rain_history" + p + ".csv")) for p in parts],
            ignore_index=True,
        )
        f = a[
            a.mandal.eq("ARDHAVEEDU")
            & a.date.str[5:].between("06", "11")
            & a.date.le("2026-11")
        ].copy()
        if (
            f.date.duplicated().any()
            or f.rain_mm.isna().any()
            or not f.groupby(f.date.str[:4]).size().eq(6).all()
        ):
            raise ValueError("Rain window is incomplete")
        totals = f.groupby(f.date.str[:4]).rain_mm.sum()
        results.append(
            pd.DataFrame(
                {"product": product, "year": totals.index, "mm": totals.values}
            )
        )
    return pd.concat(results)


def read_archive():
    chunks = []
    for name, sha in checks.items():
        src = Path("data/raw/nwdp") / name
        if hashlib.sha256(src.read_bytes()).hexdigest() != sha:
            raise ValueError("Use the original study editions")
        t = pd.read_csv(
            src, encoding="latin1", usecols=[1, 2, 4, 16, 17, 19, 20], low_memory=False
        )
        t.columns = ["site", "agency", "state", "lat", "lon", "stamp", "raw"]
        if name == "cg26.csv":
            peaks = t.assign(depth=-t.raw).groupby(["site", "lat", "lon"]).depth.max()
            peaks[peaks.between(48.9, 49.3)].to_csv(ROOT / "peak_check.csv")
        target = t.site.eq(STATION)
        if (
            not target.eq(t.lat.eq(LAT) & t.lon.eq(LON)).all()
            or not (
                t.loc[target, "agency"].eq("CGWB")
                & t.loc[target, "state"].eq("Andhra Pradesh")
            ).all()
        ):
            raise ValueError("Review site identity")
        chunks.append(t[target])
    a = pd.concat(chunks)
    idx = pd.to_datetime(a.stamp, format="%d-%m-%Y %H:%M")
    if (
        idx.duplicated().any()
        or not idx.dt.hour.isin([0, 6, 12, 18]).all()
        or idx.dt.minute.ne(0).any()
        or not (-a.raw).between(0, 60, inclusive="neither").all()
    ):
        raise ValueError("Review duplicate, clock or range")
    return pd.Series(-a.raw.values, index=idx, name="depth_m").sort_index()


def compare(x):
    # Same clock time, same dates and a conservative lower bound using observed daily ranges.
    def daily(t):
        return t.resample("D").median().dropna()

    matrix = x.groupby([x.index.normalize(), x.index.hour]).first().unstack()
    d = daily(x)
    a, b = matrix.loc["2026-05"], matrix.loc["2026-11"]
    values = {}

    def add(k, may, nov):
        values[k] = [float(may), float(nov), float(nov - may)]

    add("Daily median", d.loc["2026-05"].median(), d.loc["2026-11"].median())
    add("All readings", a.stack().median(), b.stack().median())
    for hour in [0, 6, 12, 18]:
        add(f"{hour:02d}:00", a[hour].median(), b[hour].median())
    f, g = a.dropna(), b.dropna()
    add("Complete days", f.median(axis=1).median(), g.median(axis=1).median())
    common = sorted(set(f.index.day) & set(g.index.day))
    add(
        "Matched days",
        f[f.index.day.isin(common)].median(axis=1).median(),
        g[g.index.day.isin(common)].median(axis=1).median(),
    )
    add("Daily shallowest", a.min(axis=1).median(), b.min(axis=1).median())
    add("Opposing daily extremes", a.max(axis=1).median(), b.min(axis=1).median())

    # Worst placement of all missing scheduled observations at either end of the sort.
    def padded(t, missing):
        return (
            t.reindex(
                pd.date_range(
                    t.index[0].replace(day=1), periods=t.index[0].days_in_month
                ),
                columns=[0, 6, 12, 18],
            )
            .fillna(missing)
            .median(axis=1)
            .median()
        )

    add("Missing slots low bound", padded(a, 200), padded(b, 0))
    add("Missing slots high bound", padded(a, 0), padded(b, 200))
    return (
        pd.DataFrame.from_dict(
            values, orient="index", columns=["may_m", "nov_m", "decline_m"]
        )
        .rename_axis("method")
        .reset_index()
    )


def witnesses(sensors):
    windows = [("2026-11-11", "2026-11-17"), ("2026-12-20", "2026-12-26")]
    result = []
    for n, (name, lat, lon, boundary) in enumerate(sensors["stations"]):
        if boundary != 353:
            continue
        dist = np.hypot(
            111.195 * (lat - LAT),
            111.195 * np.cos(np.deg2rad((lat + LAT) / 2)) * (lon - LON),
        )
        item = {"label": name, "km": dist}
        for month, (start, end) in zip(["nov", "dec"], windows):
            a = [
                day["level"][n]
                for daykey, day in sensors["days"].items()
                if start <= daykey <= end
                and n < len(day["level"])
                and day["level"][n] is not None
                and n not in dict(day.get("reviews", []))
            ]
            item[month + "_n"] = len(a)
            item[month + "_m"] = np.median(a) / 100 if len(a) >= 5 else np.nan
            item[month + "_range"] = (max(a) - min(a)) / 100 if len(a) >= 5 else np.nan
            if a and min(a) <= 0:
                item["zero_review"] = True
        item["status"] = (
            "sparse"
            if min(item["nov_n"], item["dec_n"]) < 5
            else "review"
            if item.get("zero_review") or max(item["nov_range"], item["dec_range"]) > 3
            else "usable"
        )
        item["change_m"] = (
            item["dec_m"] - item["nov_m"] if item["status"] == "usable" else np.nan
        )
        result.append(item)
    return pd.DataFrame(result).sort_values("km")


def audit():
    b = read_archive()
    b.loc["2026-05":].to_csv(ROOT / "slots.csv", float_format="%.4f")
    records = b.resample("D").agg(["count", "min", "median", "max"])
    records.columns = ["slots", "shallow_m", "median_m", "deep_m"]
    records.index.name = "date"
    records.to_csv(ROOT / "daily.csv", float_format="%.4f")
    c = compare(b)
    c.to_csv(ROOT / "sensitivity.csv", index=False, float_format="%.5f")
    rainfall().to_csv(ROOT / "rainfall.csv", index=False, float_format="%.2f")
    w = witnesses(json.loads((DATA / "sensor_station_daily.json").read_bytes()))
    w.to_csv(ROOT / "witnesses.csv", index=False, float_format="%.4f")
    window = b.loc["2026-05":"2026-11"]
    timeline = window.reindex(
        pd.date_range("2026-05-01", "2026-11-30 18:00", freq="6h")
    )
    day = records.median_m.loc["2026-05":"2026-11"]
    results = {
        "archives": checks,
        "rows": len(b),
        "first": str(b.index.min()),
        "last": str(b.index.max()),
        "scheduled": len(timeline),
        "observed": len(window),
        "days": int(day.count()),
        "distinct": window.nunique(),
        "max_abs_step_6h_m": timeline.diff().abs().max(),
        "max_abs_step_daily_m": day.diff().abs().max(),
        "max_run": int(
            timeline.groupby(timeline.ne(timeline.shift()).cumsum()).count().max()
        ),
        "min_november_day_m": day.loc["2026-11"].min(),
        "max_may_day_m": day.loc["2026-05"].max(),
        "november_peak_swing_m": (records.deep_m - records.shallow_m)
        .loc["2026-11"]
        .max(),
        "dec_1_26_m": records.median_m.loc["2026-12-01":"2026-12-26"].median(),
        "complete_day_count": int(
            timeline.groupby(timeline.index.normalize()).count().eq(4).sum()
        ),
    }
    for year in [2024, 2025, 2026]:
        d = records.median_m.loc[str(year)]
        results["decline_" + str(year)] = (
            d.loc[str(year) + "-11"].median() - d.loc[str(year) + "-05"].median()
        )
    results = {
        k: (round(v, 5) if isinstance(v, float) else v) for k, v in results.items()
    }
    (ROOT / "diagnostics.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )
    print(results)


if __name__ == "__main__":
    audit()
