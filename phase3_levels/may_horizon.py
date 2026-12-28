"""Issue three-month calls before attaching any later outcomes. Standalone research only."""

import json
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingRegressor,
    HistGradientBoostingClassifier,
)
from local_forecast import observations, period
from local_inputs import DATA, HERE
from may_weather import STORE

KEY = ["boundary", "t"]
SITE = ["boundary", "site", "t"]
WEATHER = ["daily_anomaly", "heat", "rain_first", "rain_second", "rain_third"]
BASE = [
    "depth",
    "d1",
    "d2",
    "d3",
    "d6",
    "d12",
    "historic",
    "sine",
    "cosine",
    "offset",
    "regional_trend",
    "regional_terminal",
]
DAILY = [
    "terminal",
    "within",
    "week_diff",
    "fortnight",
    "spread7",
    "variability",
    "swing",
]
PARAM = dict(
    max_iter=65,
    max_leaf_nodes=8,
    min_samples_leaf=32,
    random_state=49,
    l2_regularization=5,
    learning_rate=0.06,
    early_stopping=False,
)


def weather():
    x = pd.read_csv(STORE / "cpc.csv.gz")
    x["t"] = pd.PeriodIndex(x.month, freq="M").asi8
    audit = pd.read_csv(STORE / "cpc_vintages.csv")
    for field in ("created", "last_modified"):
        dates = pd.to_datetime(audit[field], utc=True).dt.tz_convert("Asia/Kolkata")
        if not dates.dt.strftime("%Y-%m").eq(audit.month).all():
            raise ValueError("Weather released after issue")
    if (
        audit.duplicated(["month", "variable"]).any()
        or not audit.groupby("month").size().eq(2).all()
        or set(x.month) != set(audit.month)
        or x.duplicated(KEY).any()
    ):
        raise ValueError("Inconsistent weather manifest")
    return x


def atmospheric(x):
    """Untrained forecast-only screen. Do not call this a prediction of metres."""
    y = x[KEY + ["rain_anomaly_mm", "daily_anomaly", "heat", "available_day"]].copy()
    y["pressure"] = -y.daily_anomaly + 0.5 * y.heat
    y["weather_alert"] = y.daily_anomaly.le(-0.5) & y.heat.ge(0.5)
    return y


def positions(frame):
    a = frame.copy()
    if "site" not in a:
        a["site"] = a.lat.astype(str) + "/" + a.lon.astype(str)
    a["t"] = pd.PeriodIndex(a.month, freq="M").asi8
    if a.duplicated(SITE).any():
        raise ValueError("Duplicate station month")
    return a.rename(columns={"median_m": "depth"})


def network(kind):
    if kind == "cg":
        return positions(observations("cg"))
    if kind == "state":
        from local_transfer import state

        return positions(state())
    if kind == "early":
        return positions(pd.read_csv(STORE / "day24.csv.gz"))
    if kind == "prior":
        return positions(pd.read_csv(STORE / "prior.csv.gz"))
    raise ValueError("Unknown network")


def lookup(reference, x, shift):
    series = reference.set_index(SITE).depth
    return series.reindex(
        pd.MultiIndex.from_arrays([x.boundary, x.site, x.t + shift])
    ).to_numpy()


def labels(reference, x):
    """For outcomes only. Require all four calendar months at a site."""
    out = x[SITE].copy()
    depths = np.column_stack([lookup(reference, x, j) for j in range(4)])
    complete = np.isfinite(depths).all(axis=1)
    out["actual"] = np.where(complete, depths[:, 3] - depths[:, 0], np.nan)
    out["end_depth"] = np.where(complete, depths[:, 3], np.nan)
    return out


def geography_table():
    return pd.read_csv(DATA / "aquifers.csv").drop(columns="mandal")


def prepared(current, full, wx, cut, *, daily=True):
    """Only earlier completed months may provide historical lags, including in day-24 replays."""
    a = current[current.t <= cut].copy()
    earlier = full[full.t < cut]
    for lag in [1, 2, 3, 6, 12]:
        a[f"d{lag}"] = a.depth - lookup(earlier, a, -lag)
    a["historic"] = lookup(earlier, a, -9) - lookup(earlier, a, -12)
    a["offset"] = a.depth - a.groupby(KEY).depth.transform("median")
    a["terminal"] = 0.0
    if daily:
        a["terminal"] = a.end7 - a.depth
        a["within"] = a.end7 - a.first7
        a["week_diff"] = a.end7 - a.prior7
        a["fortnight"] = a.end14 - a.depth
    a["week"] = a.terminal.fillna(0)
    a["sine"] = np.sin(a.t % 12 * np.pi / 6)
    a["cosine"] = np.cos(a.t % 12 * np.pi / 6)
    # Same-month, same-region median signals use a single vote per boundary.
    geo = geography_table()
    registry = json.loads(
        (HERE.parent / "app/data/mandal_groundwater_records_v2.json").read_bytes()
    )["records"]
    districts = {
        r["identity"]["mandalId"]: r["identity"]["districtName"] for r in registry
    }
    geo["region"] = geo.mandal_id.map(districts)
    if geo.region.isna().any():
        raise ValueError("Unknown boundary")
    a = a.merge(geo, on="boundary", validate="m:1")
    g = a.groupby(["region", "t", "boundary"], as_index=False)[["d1", "week"]].median()
    pooled = g.groupby(["region", "t"], as_index=False)[["d1", "week"]].median()
    a = a.merge(
        pooled.rename(columns={"d1": "regional_trend", "week": "regional_terminal"}),
        on=["region", "t"],
        validate="m:1",
    )
    return a.merge(
        wx[wx.t <= cut].drop(columns="month"), on=KEY + ["mandal_id"], validate="m:1"
    )


def fit(train, test, cols):
    if train.actual.round(6).ge(2).nunique() != 2 or len(train) < 200:
        raise ValueError("Insufficient history")
    reg = HistGradientBoostingRegressor(loss="absolute_error", **PARAM).fit(
        train[cols], train.residual
    )
    cls = HistGradientBoostingClassifier(**PARAM).fit(
        train[cols], train.actual.round(6) >= 2
    )
    return reg.predict(test[cols]), cls.predict_proba(test[cols])[:, 1]


def alerts(rows):
    """Freeze flags across every eligible mandal before matching benchmarks."""
    a = rows.copy()
    a["watch"] = a.model.round(6).ge(2) | a.risk.ge(0.35)
    a["rank"] = a.groupby("t").risk.rank(method="first", ascending=False)
    a["top10"] = a["rank"] <= np.ceil(a.groupby("t").risk.transform("size") * 0.10)
    return a


def forecast(
    current,
    full,
    wx,
    cut,
    *,
    daily=True,
    partial=False,
    ablate=True,
    lag=False,
    intervals=False,
):
    if lag:
        if daily or partial:
            raise ValueError("Lagged origin requires monthly input")
        # Shift the features only. Labels still measure the issue month through the target.
        current = full[full.t < cut].copy()
        current["t"] += 1
    a = prepared(
        current,
        current if lag else full,
        wx[wx.available_day <= 24] if partial else wx,
        cut,
        daily=daily,
    )
    limit = cut - int(partial or lag)
    # No current partial-month label can be used even for learning.
    train = a[a.t + 3 <= limit].copy()
    outcome = labels(full[full.t <= limit], train)
    train = train.merge(outcome, on=SITE, validate="1:1").dropna(subset=["actual"])
    train["residual"] = train.actual - train.week
    test = a[a.t == cut].copy()
    if test.empty:
        raise ValueError("Missing issue month")
    test["last_label"] = train.t.max() + 3
    features = BASE + (DAILY if daily else [])
    rocks = ["rock_share"] + [c for c in a if c.startswith("frac_")]
    variants = {"model": features + rocks + WEATHER}
    if ablate:
        variants.update(no_wx=features + rocks, no_map=features + WEATHER)
    outputs = [
        "model",
        "risk",
        "hold",
        "week",
        "trend",
        "blend",
        "last_label",
        "rock_share",
        "start_depth",
        "predicted_depth",
    ]
    test["hold"] = 0.0
    test["trend"] = np.maximum(
        -test.depth, test.week + 0.5 * test.d1.fillna(0).clip(-4, 4)
    )
    for key, cols in variants.items():
        delta, prob = fit(train, test, cols)
        test[key] = np.maximum(-test.depth, test.week + delta)
        test["risk" if key == "model" else key + "_risk"] = prob
        if key != "model":
            outputs.extend([key, key + "_risk"])
    test["blend"] = 0.5 * test.model + 0.5 * test.week
    test["start_depth"] = test.depth
    test["predicted_depth"] = test.depth + test.model
    # When the start month is not complete, predict the absolute depth separately.
    if lag or partial or intervals:
        cols = variants["model"]
        y = train.end_depth - train.depth - train.week

        def level(loss, **kw):
            model = HistGradientBoostingRegressor(loss=loss, **PARAM, **kw).fit(
                train[cols], y
            )
            return np.maximum(0, test.depth + test.week + model.predict(test[cols]))

        if lag or partial:
            test["predicted_depth"] = level("absolute_error")
        if intervals:
            test["low"] = np.minimum(
                test.predicted_depth, level("quantile", quantile=0.10)
            )
            test["high"] = np.maximum(
                test.predicted_depth, level("quantile", quantile=0.90)
            )
            outputs += ["low", "high"]
    test["scenario"] = np.maximum(
        -test.depth,
        test.week
        + (-test.daily_anomaly + 0.5 * test.heat).clip(0, 1)
        * (test.d2 / 2).fillna(0).clip(0, 4)
        * 1.75,
    )
    outputs += ["scenario"]
    group = test.groupby(KEY, sort=True)
    out = group[outputs].median()
    out["eligible_sites"] = group.site.size()
    out["week_sites"] = group.terminal.count() if daily else 0
    return alerts(out.reset_index()), test[SITE + outputs]


def historical_2026(prior, wx):
    """May 2026 only. No 2026 readings, no later AP inventory, no weather observations."""
    cut = period("2026-05")
    if prior.t.max() > period("2025-12"):
        raise ValueError("Future reading in prior archive")
    past = labels(prior, prior).dropna().groupby(KEY, as_index=False).actual.median()
    x = wx[wx.t <= cut].merge(
        geography_table(), on=["mandal_id", "boundary"], validate="m:1"
    )
    x["sine"] = np.sin(x.t % 12 * np.pi / 6)
    x["cosine"] = np.cos(x.t % 12 * np.pi / 6)
    train = past.merge(x, on=KEY, validate="1:1")
    train["residual"] = train.actual
    test = x[x.t == cut][x.columns].copy()
    predictors = (
        ["sine", "cosine", "rock_share"]
        + [c for c in x if c.startswith("frac_")]
        + WEATHER
    )
    test["model"], test["risk"] = fit(train, test, predictors)
    return alerts(test[KEY + ["model", "risk"]].sort_values(KEY))
