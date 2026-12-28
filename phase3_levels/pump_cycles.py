"""Run at the study revision in the groundwater repository with the original local NWDP CSVs."""

import hashlib
from pathlib import Path

import pandas as pd
import pump_analysis as pa

root = pa.DATA / "study"
checks = {
    "cg21.csv": "395f1aa236d61a680653cc03148892f7d2e6d46d9989725e66b655829f6957c7",
    "cg26.csv": "b3faf2e687b207dd4eb5d87c9c11eb56b2a46ec282f5f6fb56aa389f351a0f04",
}


def audit():
    frames = []
    for name, sha in checks.items():
        f = Path("data/raw/nwdp") / name
        assert hashlib.sha256(f.read_bytes()).hexdigest() == sha
        d = pd.read_csv(
            f, encoding="latin1", usecols=[1, 2, 4, 16, 17, 19, 20], low_memory=False
        )
        d.columns = ["label", "agency", "state", "lat", "lon", "time", "value"]
        assert d.agency.eq("CGWB").all() and d.state.eq("Andhra Pradesh").all()
        frames.append(d)
    levels = pa.levels()
    a = pd.concat(frames).merge(
        levels[
            ["station_code", "lat", "lon", "label", "supported_depth_m", "boundary"]
        ].drop_duplicates(),
        on=["label", "lat", "lon"],
        validate="m:1",
    )
    a = a.drop_duplicates()
    a = a[~a.duplicated(["station_code", "time"], keep=False)].copy()
    a["depth"] = -pd.to_numeric(a.value, errors="coerce")
    a = a[
        a.depth.between(0, 60, inclusive="neither") & a.depth.le(a.supported_depth_m)
    ].copy()
    a["ts"] = pd.to_datetime(a.time, format="%d-%m-%Y %H:%M")
    a["hour"] = a.ts.dt.hour
    full = a.sort_values(["station_code", "ts"]).copy()
    full["month"] = full.ts.dt.strftime("%Y-%m")
    full = full.merge(
        levels[["station_code", "month", "repeat_hold"]],
        on=["station_code", "month"],
        validate="m:1",
    )
    full = full[full.month.le("2026-11")].sort_values(["station_code", "ts"])
    new = (
        full.station_code.ne(full.station_code.shift())
        | full.month.ne(full.month.shift())
        | full.depth.ne(full.depth.shift())
        | full.ts.diff().ne(pd.Timedelta(hours=6))
    )
    full["run"] = new.cumsum()
    runs = full.groupby(
        ["station_code", "boundary", "label", "month", "repeat_hold", "run"],
        as_index=False,
    ).agg(
        first=("ts", "min"),
        last=("ts", "max"),
        reading_m=("depth", "first"),
        samples=("depth", "size"),
    )
    best = (
        runs.sort_values(["samples", "first"], ascending=[False, True])
        .drop_duplicates(["station_code", "month"])
        .sort_values(["boundary", "month"])
    )
    best[best.repeat_hold | best.samples.ge(29)].drop(columns="run").to_csv(
        root / "repeated_runs.csv", index=False
    )
    a["day"] = (a.ts - pd.Timedelta(hours=6)).dt.normalize()
    a = a[
        a.day.dt.month.eq(a.ts.dt.month)
        & a.ts.dt.minute.eq(0)
        & a.hour.isin([0, 6, 12, 18])
    ]
    days = (
        a.pivot(
            index=["boundary", "label", "station_code", "day"],
            columns="hour",
            values="depth",
        )[[6, 12, 18, 0]]
        .dropna()
        .reset_index()
    )
    days["month"] = days.day.dt.strftime("%Y-%m")
    days = days.merge(levels[["station_code", "month", "repeat_hold"]], validate="m:1")
    days = days.loc[days.month.le("2026-11")].copy()
    days["mid_excess_cm"] = 50 * (days[12] + days[18] - days[6] - days[0])
    days["amplitude_cm"] = 100 * (
        days[[6, 12, 18, 0]].max(axis=1) - days[[6, 12, 18, 0]].min(axis=1)
    )
    days["positive_5cm"] = days.mid_excess_cm.ge(5)
    q = days.groupby(
        ["boundary", "label", "station_code", "month", "repeat_hold"], as_index=False
    ).agg(
        complete_days=("day", "size"),
        mid_excess_cm=("mid_excess_cm", "median"),
        amplitude_cm=("amplitude_cm", "median"),
        days_ge_5cm=("positive_5cm", "sum"),
    )
    q = q[q.complete_days.ge(20)].copy()
    m = pd.read_csv(pa.DATA / "study/monthly.csv")
    q = q.merge(
        m[["boundary", "month", "mandal", "ag_kwh_per_service"]],
        on=["month", "boundary"],
        validate="m:1",
    )
    q.to_csv(root / "well_day_cycle.csv", index=False, float_format="%.5f")
    print(len(q), q.complete_days.sum())
    q0 = q.groupby(["boundary", "month", "mandal"], as_index=False)[
        ["mid_excess_cm", "amplitude_cm", "ag_kwh_per_service"]
    ].median()
    print(pa.metric(q0, "mid_excess_cm", "ag_kwh_per_service"))
    sel = q[q.month.between("2026-05", "2026-08") & q.boundary.isin(pa.FOCUS)]
    print(
        sel.pivot(
            index=["mandal", "label"], columns="month", values="mid_excess_cm"
        ).round(2)
    )
    print(
        sel.pivot(
            index=["mandal", "label"], columns="month", values="amplitude_cm"
        ).round(2)
    )


if __name__ == "__main__":
    audit()
