"""Observation-time forecasts for two distinct networks. Positive change = deeper."""

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)
from local_inputs import DATA, HERE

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
    "rain1",
    "rain3",
    "local",
    "spread",
]
BKEY = ["boundary", "origin"]
SPOT = ["boundary", "site", "origin"]


def period(text):
    return pd.Period(text, freq="M").ordinal


def observations(network):
    if network == "cg":
        x = pd.read_csv(DATA / "cg_months.csv.gz")
        x = x[x.ok & x.distance_m.gt(250)].copy()
        x["site"] = x.lat.astype(str) + "/" + x.lon.astype(str)
        x["completion"] = "unknown"
        return x.rename(columns={"median_m": "depth"})
    if network == "ap":
        x = pd.read_csv(DATA / "ap_months.csv.gz")
        x["site"] = x.completion + "/" + x.site.astype(str)
        return x
    raise ValueError(network)


RECENT = ["terminal", "within", "dweek", "fortnight", "spread7", "variability", "swing"]


def history(x):
    a = x[["boundary", "completion", "site", "month", "depth"]].copy()
    if "end7" in x:
        a["terminal"] = x.end7 - x.depth
        a["within"] = x.end7 - x.first7
        a["dweek"] = x.end7 - x.prior7
        a["fortnight"] = x.end14 - x.depth
        a[["spread7", "variability", "swing"]] = x[["spread7", "variability", "swing"]]
    a["origin"] = pd.PeriodIndex(a.month, freq="M").asi8
    a = a.sort_values(SPOT).reset_index(drop=True)
    w = a.set_index(SPOT).depth
    if not w.index.is_unique:
        raise ValueError("Duplicate site-month")

    def at(lag):
        return w.reindex(
            pd.MultiIndex.from_arrays([a.boundary, a.site, a.origin - lag])
        ).to_numpy()

    for lag in (1, 2, 3, 6, 12):
        a[f"d{lag}"] = a.depth - at(lag)
    phase = (a.origin % 12) * np.pi / 6
    a["sine"] = np.sin(phase)
    a["cosine"] = np.cos(phase)
    # Seasonal movement last year, past values only.
    a["historic"] = at(9) - at(12)
    local = a.groupby(BKEY + ["completion"]).depth
    a["local"] = a.depth - local.transform("median")
    a["spread"] = local.transform("max") - local.transform("min")
    for step in (1, 2, 3):
        a[f"ahead{step}"] = at(-step)
    rain = pd.read_csv(HERE / "data/mandal_rain_history_chirps.csv")
    r = rain.set_index(
        ["boundary_index", pd.PeriodIndex(rain.date, freq="M").asi8]
    ).rain_mm
    prev = [
        r.reindex(pd.MultiIndex.from_arrays([a.boundary, a.origin - k])).to_numpy()
        for k in [1, 2, 3]
    ]
    a["rain1"] = prev[0]
    a["rain3"] = sum(prev)
    geology = pd.read_csv(DATA / "aquifers.csv")
    return a.merge(
        geology.drop(columns=["mandal_id", "mandal"]), on="boundary", validate="m:1"
    )


def window(frame, lead):
    # All experiments predict total change over three months.
    if lead not in (1, 2, 3):
        raise ValueError(lead)
    a = frame.copy()
    for lag in range(1, 4 - lead):
        a = a[a[f"d{lag}"].notna()].copy()
    a["seen"] = a[f"d{3 - lead}"] if lead < 3 else 0.0
    a["start"] = a.depth - a.seen
    a["target"] = a.origin + lead
    valid = a[[f"ahead{k}" for k in range(1, lead + 1)]].notna().all(axis=1)
    a["move"] = (a[f"ahead{lead}"] - a.depth).where(valid)
    a["actual"] = a.move + a.seen
    return a


def fit_window(a, cutoff, *, ablate=False, full=True, recent=False):
    train = a[(a.target <= cutoff) & a.actual.notna()].copy()
    test = a[a.origin == cutoff].copy()
    if test.empty or len(train) < 150:
        raise ValueError("Insufficient history")
    if train.completion.nunique() != 1 or set(test.completion) != set(train.completion):
        raise ValueError("Fit each construction class independently")
    params = dict(
        learning_rate=0.06,
        max_iter=65,
        max_leaf_nodes=9,
        min_samples_leaf=30,
        l2_regularization=4.0,
        early_stopping=False,
        random_state=19,
    )
    geo = [c for c in a if c.startswith("frac_")] + ["rock_share"]
    cols = BASE + geo
    if recent:
        cols = BASE + ["rock_share"] + geo[:-1] + RECENT

    def regression(columns, loss="absolute_error", **kw):
        model = HistGradientBoostingRegressor(loss=loss, **params, **kw)
        model.fit(train[columns], train.move)
        return model.predict(test[columns])

    test["trained_to"] = int(train.target.max())
    test["estimate"] = test.seen + np.maximum(-test.depth, regression(cols))
    if ablate:
        test["without_map"] = test.seen + np.maximum(-test.depth, regression(BASE))
    if full:
        event = train.actual.round(6).ge(2)
        if event.nunique() != 2:
            raise ValueError("Too few extremes to fit")
        model = HistGradientBoostingClassifier(**params)
        model.fit(train[cols], event)
        test["risk"] = model.predict_proba(test[cols])[:, 1]
        test["predicted_m"] = test.start + test.estimate
        low = test.depth + regression(cols, "quantile", quantile=0.1)
        high = test.depth + regression(cols, "quantile", quantile=0.9)
        test["lower_m"] = np.maximum(0, np.minimum(test.predicted_m, low))
        test["upper_m"] = np.maximum(test.predicted_m, high)
        test["observed_m"] = test.start + test.actual
    return test


def summarize(sites):
    # Membership, medians, and range are frozen before attaching end observations.
    g = sites.groupby(BKEY, sort=True)
    summary = g.agg(
        model=("estimate", "median"),
        carry=("seen", "median"),
        locations=("site", "size"),
        lower_m=("lower_m", "min"),
        upper_m=("upper_m", "max"),
        typical_m=("predicted_m", "median"),
        peak_site_risk=("risk", "max"),
        median_site_risk=("risk", "median"),
        trained_to=("trained_to", "max"),
        dominant=("dominant", "first"),
        rock_share=("rock_share", "first"),
    )
    if "without_map" in sites:
        summary["without_map"] = g.without_map.median()
    # Watch rule fixed across horizons. Peak site score is a ranking, not P(any).
    summary["alert"] = (
        (summary.model.round(6) >= 2)
        | (summary.median_site_risk >= 0.35)
        | (summary["carry"].round(6) >= 2)
    )
    summary["site_watch"] = summary.peak_site_risk >= 0.35
    return summary.reset_index()


def truth(sites):
    return sites.groupby(BKEY, as_index=False).agg(
        observed=("actual", "median"),
        n=("actual", "count"),
        worst=("actual", "max"),
        low_obs=("observed_m", "min"),
        high_obs=("observed_m", "max"),
    )


def check_identity():
    from build_nwdp import geography

    ids = geography()[0]
    z = pd.read_csv(DATA / "aquifers.csv")
    if list(z.boundary) != list(range(len(ids))) or list(z.mandal_id) != [
        r["mandalId"] for r in ids
    ]:
        raise ValueError("Review changed mandal identifiers before use")
    return ids
