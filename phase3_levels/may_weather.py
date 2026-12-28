"""Preserve dated CPC anomalies over AP. No observed target-month weather or groundwater labels."""

import argparse
from pathlib import Path
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import re

import numpy as np
import pandas as pd
import netCDF4 as nc
from scipy.interpolate import RegularGridInterpolator
from local_inputs import DATA, RAW
from build_nwdp import geography

BASE = "https://ftp.cpc.ncep.noaa.gov/NMME/realtime_anom/ENSMEAN/"
STORE = DATA.parent / "may_horizon"
VARIABLES = {"prate": "mm/s", "tmp2m": "K"}
GZIP = {"method": "gzip", "mtime": 0}


def source(key, var):
    return f"{BASE}{key}0800/NMME.{var}.{key}.ENSMEAN.anom.nc"


def parse_issue(folder, month, points):
    key = month.strftime("%Y%m")
    y = {}
    audit = []
    for variable, unit in VARIABLES.items():
        path = folder / f"{key}-{variable}.nc"
        header = path.with_suffix(".hdr").read_text()
        modified = parsedate_to_datetime(
            re.findall("Last-Modified: (.*)", header, re.I)[-1]
        ).astimezone(timezone.utc)
        with nc.Dataset(path) as ds:
            created = datetime.strptime(
                ds.creation_date, "%a %b %d %H:%M:%S %Y"
            ).replace(tzinfo=timezone.utc)
            if not (modified.strftime("%Y%m") == created.strftime("%Y%m") == key):
                raise ValueError(f"Historical release date not established for {key}")
            start = month.ordinal + 120
            if not (
                ds["fcst"].units == unit
                and ds["target"].units.startswith("months since 1960-01")
                and ds["initial_time"][0] == start
                and np.array_equal(ds["target"][:4], np.arange(start, start + 4))
            ):
                raise ValueError("Check anomaly units and target indexing")
            lat = ds["lat"][:].data
            lon = ds["lon"][:].data
            grid = ds["fcst"][1:4].filled(np.nan)
            daily = np.column_stack(
                [RegularGridInterpolator((lat, lon), a)(points) for a in grid]
            )
            if not np.isfinite(daily).all():
                raise ValueError("Incomplete regional field")
            y[variable] = daily * (86400 if variable == "prate" else 1)
            audit.append(
                dict(
                    month=str(month),
                    variable=variable,
                    created=created.isoformat(),
                    last_modified=modified.isoformat(),
                    url=source(key, variable),
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                )
            )
    lengths = np.array([(month + k).days_in_month for k in (1, 2, 3)])
    rain = y["prate"] @ lengths
    result = pd.DataFrame(
        dict(
            boundary=np.arange(len(points)),
            month=str(month),
            rain_anomaly_mm=rain,
            daily_anomaly=rain / lengths.sum(),
            heat=y["tmp2m"] @ lengths / lengths.sum(),
            rain_first=y["prate"][:, 0],
            rain_second=y["prate"][:, 1],
            rain_third=y["prate"][:, 2],
            available_day=max(
                pd.Timestamp(r["last_modified"]).tz_convert("Asia/Kolkata").day
                for r in audit
            ),
        )
    )
    if any(
        pd.Timestamp(r["last_modified"]).tz_convert("Asia/Kolkata").strftime("%Y%m")
        != key
        for r in audit
    ):
        raise ValueError("Late local delivery")
    return result, audit


def weather(folder):
    ids, _, areas = geography()
    # The polygon is a fixed query location. A one-degree grid cannot resolve individual wells.
    points = np.array([(a.centroid.y, a.centroid.x) for a in areas])
    out = []
    receipts = []
    for m in pd.period_range("2018-05", "2026-12", freq="M"):
        if m.month != 5 and m < pd.Period("2019-06"):
            continue
        p, r = parse_issue(folder, m, points)
        out.append(p)
        receipts.extend(r)
    pd.DataFrame(receipts).to_csv(STORE / "cpc_vintages.csv", index=False)
    frame = pd.concat(out, ignore_index=True)
    frame["mandal_id"] = frame.boundary.map(lambda k: ids[k]["mandalId"])
    frame.to_csv(
        STORE / "cpc.csv.gz", index=False, compression=GZIP, float_format="%.8f"
    )
    print("Weather months", frame.month.nunique())


def partial():
    import local_telemetry

    x = local_telemetry.read(RAW, through_day=24)
    x = x[x.ok & (x.distance_m > 250)].copy()
    if (x["last"].dt.day > 24).any():
        raise ValueError("Future reading")
    cols = [
        "boundary",
        "lat",
        "lon",
        "month",
        "last",
        "median_m",
        "first7",
        "prior7",
        "end7",
        "recent_days",
        "end14",
        "spread7",
        "swing",
        "variability",
    ]
    x[cols].to_csv(
        STORE / "day24.csv.gz", index=False, compression=GZIP, float_format="%.9f"
    )
    print("Passing day 24", len(x))


def prior():
    import local_telemetry

    path = RAW / "cg21.csv"
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "395f1aa236d61a680653cc03148892f7d2e6d46d9989725e66b655829f6957c7"
    ):
        raise ValueError("Unexpected January 2026 vintage")
    a = local_telemetry.read(RAW, names=["cg21.csv"])
    # No later inventories, current site roster or spatial exclusions in this training file.
    a = a[a.ok & (a.month <= "2025-12")].copy()
    a[["boundary", "lat", "lon", "month", "median_m"]].to_csv(
        STORE / "prior.csv.gz", index=False, compression=GZIP, float_format="%.9f"
    )
    print("Historical months", len(a), a.month.max())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--weather", type=Path)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--prior", action="store_true")
    args = p.parse_args()
    STORE.mkdir(exist_ok=True)
    if args.prior:
        prior()
    if args.partial:
        partial()
    if args.weather:
        weather(args.weather)
