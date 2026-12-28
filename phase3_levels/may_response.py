"""Exploratory checks after inspecting the fixed cohort. No operating thresholds fitted to these outcomes."""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor, LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import may_horizon as mh
from evaluate_may import KEY, CUTS, summary, export
from audit_local import paired


def factors(x, daily):
    a = x.copy()
    a["cos2"] = 2 * a.cosine**2 - 1
    a["sin2"] = 2 * a.sine * a.cosine
    a["logdepth"] = np.log1p(a.depth)
    a["recession"] = a.d2 / 2
    a["depletion"] = (a.d1 + a.recession) / 2
    a["stress"] = -a.daily_anomaly + 0.5 * a.heat
    a["local_rate"] = a.d1 - a.regional_trend
    cols = [
        "logdepth",
        "d1",
        "d2",
        "d3",
        "d6",
        "d12",
        "historic",
        "sine",
        "cosine",
        "sin2",
        "cos2",
        "offset",
        "regional_trend",
        "regional_terminal",
        "local_rate",
        "rock_share",
        "daily_anomaly",
        "heat",
        "rain_first",
        "rain_second",
        "rain_third",
    ]
    if daily:
        cols += mh.DAILY
    for c in [
        "logdepth",
        "d1",
        "d3",
        "week",
        "rock_share",
        "regional_trend",
        "variability" if daily else "d6",
    ]:
        for k in ["stress", "sine", "cosine"]:
            a[c + "_" + k] = a[c] * a[k]
            cols.append(c + "_" + k)
    return a, cols


def response(frame, truth, cut, daily, early):
    a, cols = factors(frame[frame.t <= cut], daily)
    stop = cut - int(early)
    train = a[a.t + 3 <= stop]
    train = train.merge(
        mh.labels(truth[truth.t <= stop], train), on=mh.SITE, validate="1:1"
    ).dropna(subset=["actual"])
    test = a[a.t == cut].copy()
    if test.empty:
        raise ValueError("No eligible issue")
    # Winsorization, imputation and scaling all use past training rows only.
    data = train[cols]
    med = data.median().fillna(0)
    lo, hi = data.quantile(0.01), data.quantile(0.99)

    def matrix(x):
        return x[cols].fillna(med).clip(lower=lo, upper=hi, axis=1).to_numpy()

    scaler = StandardScaler().fit(matrix(train))
    X = scaler.transform(matrix(train))
    Xt = scaler.transform(matrix(test))
    reg = HuberRegressor(epsilon=1.35, alpha=20, max_iter=500).fit(
        X, train.actual - train.week
    )
    clf = LogisticRegression(C=0.03, max_iter=500).fit(X, train.actual.ge(2))
    test["linear"] = np.maximum(-test.depth, test.week + reg.predict(Xt))
    test["linear_risk"] = clf.predict_proba(Xt)[:, 1]
    # A dry-season stress scenario. Dampen the last two months of movement instead of extrapolating indefinitely.
    dry = test.stress.clip(0.0, 1.0)
    test["stress_case"] = np.maximum(
        -test.depth,
        test.week + dry * test.recession.fillna(0).clip(0, 4) * (1 + 0.5 + 0.25),
    )
    grouped = test.groupby(KEY, as_index=False)[
        ["linear", "linear_risk", "stress_case"]
    ].median()
    return grouped


def evaluate(group, name, forecast, rows, diffs):
    methods = ["model", "linear", "stress_case", "balanced"]
    if "paired" in group:
        methods.extend(["paired", "parallel_change_m"])
    for arm in methods:
        if arm not in group:
            continue
        d = group.dropna(subset=[arm])
        rows.append(
            summary(d, name, forecast, arm, d[arm], d[arm].round(6) >= 2, d[arm])
        )
        for base in [
            "week",
            "parallel_change_m" if "parallel_change_m" in d else "hold",
        ]:
            diffs.append(
                dict(series=name, group=forecast, **paired(d, "actual", arm, base))
            )
    for kind in ["linear_risk", "mixed_risk"]:
        if kind in group:
            rows.append(
                summary(
                    group, name, forecast, kind, None, group[kind] >= 0.35, group[kind]
                )
            )


def run(folder):
    results = []
    errors = []
    wx = mh.weather()
    for mode, daily, early, path in [
        ("CGWB", True, False, "matched-308.csv"),
        ("CGWB early", True, True, "one-week-lag.csv"),
        ("AP", False, False, "ap-paired.csv"),
    ]:
        obs = mh.network("cg" if daily else "state")
        src = mh.network("early") if early else obs
        frame = mh.prepared(
            src,
            obs,
            wx[wx.available_day <= 24] if early else wx,
            max(CUTS),
            daily=daily,
        )
        parts = pd.concat(
            [response(frame, obs, c, daily, early) for c in CUTS], ignore_index=True
        )
        hold = pd.read_csv(folder / path)
        d = hold.merge(parts, on=KEY, validate="1:1")
        d["balanced"] = (d.linear + d.model) / 2
        d["mixed_risk"] = (d.linear_risk + d.risk) / 2
        if mode == "AP":
            d["paired"] = (d.parallel_change_m + d.model) / 2
        export(d, folder / ("response-" + mode.replace(" ", "-") + ".csv"))
        subs = {
            "all": d,
            "mapped rock": d[d.rock_share >= 0.5],
            "original hard rock": d[d.aquifer_type == "hard_rock"],
        }
        subs.update({str(t // 12 + 1970): v for t, v in d.groupby("t")})
        for group, part in subs.items():
            evaluate(part, mode, group, results, errors)
    export(pd.DataFrame(results), folder / "exploratory.csv")
    export(pd.DataFrame(errors), folder / "exploratory-errors.csv")
    print(
        pd.DataFrame(results)
        .query("group=='all'")[
            ["series", "arm", "n", "hits", "false", "mae", "within_issue_auc"]
        ]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=mh.HERE.parent / "data/raw/experiments/may-horizon"
    )
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
