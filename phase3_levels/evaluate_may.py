"""Frozen May–August audit. Training sites, inputs and scores are separated from labels."""

import argparse
from pathlib import Path
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits
from sklearn.metrics import roc_auc_score
from audit_local import paired
import may_horizon as mh

KEY = mh.KEY
CUTS = [mh.period(f"{year}-05") for year in (2024, 2025, 2026)]


def export(df, p):
    df.to_csv(p, index=False, float_format="%.8f")


def summary(x, kind, scope, arm, pred, flag, risk=None):
    good = x.actual.notna() & flag.notna()
    y = x.actual[good]
    f = flag[good].astype(bool)
    event = y.round(6) >= 2
    row = dict(
        series=kind,
        group=scope,
        arm=arm,
        n=len(y),
        unscored=len(x) - len(y),
        cases=int(event.sum()),
        calls=int(f.sum()),
        hits=int((event & f).sum()),
        missed=int((event & ~f).sum()),
        false=int((~event & f).sum()),
        unscored_calls=int(flag[~good].eq(True).sum()),
    )
    if pred is not None:
        err = pred[good] - y
        row.update(
            mae=err.abs().mean(), bias=err.mean(), within1=(err.abs() <= 1).mean()
        )
    if risk is not None and event.nunique() > 1:
        row["auc"] = roc_auc_score(event, risk[good])
        by = []
        for _, v in x.loc[good].groupby("t"):
            actual = v.actual.round(6) >= 2
            if actual.nunique() > 1:
                by.append(
                    (
                        roc_auc_score(actual, risk.loc[v.index]),
                        actual.sum() * (~actual).sum(),
                    )
                )
        if by:
            row["within_issue_auc"] = np.average(
                [a for a, b in by], weights=[b for a, b in by]
            )
    return row


def scores(frame, kind, results, errors):
    blocks = {"all": frame}
    if "rock_share" in frame:
        blocks["mapped rock"] = frame[frame.rock_share >= 0.5]
    if "aquifer_type" in frame:
        blocks["original hard rock"] = frame[frame.aquifer_type == "hard_rock"]
    blocks.update({str(k): g for k, g in frame.groupby(frame.t // 12 + 1970)})
    for label, x in blocks.items():
        for arm in (
            "hold",
            "parallel_change_m",
            "week",
            "trend",
            "scenario",
            "no_wx",
            "no_map",
            "model",
            "blend",
        ):
            if arm not in x:
                continue
            results.append(
                summary(
                    x,
                    kind,
                    label,
                    arm,
                    x[arm],
                    x[arm].round(6).ge(2).where(x[arm].notna()),
                    x[arm],
                )
            )
        if "model" in x:
            for col in ["watch", "top10"]:
                results.append(summary(x, kind, label, col, None, x[col], x.risk))
        if "pressure" in x:
            results.append(
                summary(
                    x, kind, label, "weather only", None, x.weather_alert, x.pressure
                )
            )
        if label in ["all", "original hard rock", "mapped rock"]:
            for v, ref in [
                ("model", "hold"),
                ("model", "week"),
                ("model", "no_wx"),
                ("week", "hold"),
                ("blend", "week"),
                ("trend", "week"),
                ("scenario", "week"),
                ("model", "parallel_change_m"),
            ]:
                if v not in x or (ref != "hold" and ref not in x):
                    continue
                use = x.dropna(subset=["actual", v] + ([] if ref == "hold" else [ref]))
                if not use.empty:
                    errors.append(
                        dict(series=kind, group=label, **paired(use, "actual", v, ref))
                    )


def issue_set(current, reference, wx, cuts, **kw):
    sets = [mh.forecast(current, reference, wx, t, **kw) for t in cuts]
    return [pd.concat(dataset, ignore_index=True) for dataset in zip(*sets)]


def attach(calls, sites, reference):
    actual = mh.labels(reference, sites)
    base = actual.groupby(KEY, as_index=False).agg(
        actual=("actual", "median"),
        observed_sites=("actual", "count"),
        end_depth=("end_depth", "median"),
    )
    x = calls.merge(base, on=KEY, validate="1:1", how="left")
    x["absolute_level_error"] = (x.predicted_depth - x.end_depth).abs()
    return x


def run(folder, extra=True):
    folder.mkdir(exist_ok=True, parents=True)
    wx = mh.weather()
    cg = mh.network("cg")
    early = mh.network("early")
    state = mh.network("state")
    prior = mh.network("prior")
    # Each variant issues to its full eligible population before the fixed file is read.
    screen = mh.atmospheric(wx[wx.t.isin(CUTS)])
    archived = mh.historical_2026(prior, wx)
    export(screen, folder / "forecast-only.csv")
    export(archived, folder / "historical-2026.csv")
    forecasts = issue_set(cg, cg, wx, CUTS)
    partial = issue_set(early, cg, wx, CUTS, partial=True, intervals=True)
    gov = issue_set(state, state, wx, CUTS, daily=False)
    lagged = issue_set(state, state, wx, CUTS, daily=False, lag=True, intervals=True)
    lag_ap = attach(*lagged, state)
    export(lag_ap, folder / "ap-one-month-lag.csv")
    export(forecasts[0], folder / "predictions.csv")
    export(forecasts[1], folder / "site-predictions.csv")
    full = attach(*forecasts, cg)
    export(full, folder / "eligible.csv")
    fixed = pd.read_csv(mh.DATA / "fixed.csv")
    fixed["t"] = (fixed.year - 1970) * 12 + 4
    joined = fixed.merge(full, on=KEY, how="left", validate="1:1")
    if (
        len(joined) != 308
        or not np.allclose(joined.cgwb_change_m, joined.actual, atol=1e-6, rtol=0)
        or not joined.observed_sites.eq(joined.sites).all()
    ):
        raise ValueError("Fixed sample changed")
    joined["major"] = joined.actual.round(6) >= 2
    if joined.major.sum() != 33:
        raise ValueError("Unexpected major-decline count")
    dated = joined.drop(columns=[c for c in archived if c not in KEY]).merge(
        screen, on=KEY, validate="1:1"
    )
    only = dated[dated.year.eq(2026)][
        KEY + ["actual", "rock_share", "aquifer_type"]
    ].merge(archived, on=KEY, validate="1:1")
    only["hold"] = 0.0
    late = (
        fixed[KEY + ["aquifer_type", "cgwb_change_m"]]
        .rename(columns={"cgwb_change_m": "actual"})
        .merge(partial[0], on=KEY, how="left", validate="1:1")
    )
    authority = attach(*gov, state)
    export(authority, folder / "ap-state.csv")
    export(late, folder / "one-week-lag.csv")
    export(attach(*partial, cg), folder / "all-week-lag.csv")
    export(only, folder / "historical-scored-2026.csv")
    results = []
    errors = []
    for table, kind in [
        (joined, "CGWB May"),
        (full, "all eligible"),
        (late, "CGWB day 24"),
        (lag_ap, "AP prior month"),
        (authority, "AP state"),
        (only, "dated 2026"),
        (
            dated[
                KEY
                + ["actual", "rock_share", "aquifer_type", "pressure", "weather_alert"]
            ],
            "dated weather",
        ),
    ]:
        scores(table, kind, results, errors)
    z = joined.merge(screen, on=KEY, validate="1:1").merge(
        archived.rename(
            columns={
                "model": "archived_change",
                "risk": "archived_risk",
                "watch": "archived_watch",
            }
        )[KEY + ["archived_change", "archived_risk", "archived_watch"]],
        on=KEY,
        how="left",
        validate="1:1",
    )
    export(z, folder / "matched-308.csv")
    export(
        z[z.major].sort_values("actual", ascending=False), folder / "declines-33.csv"
    )
    export(pd.DataFrame(results), folder / "scores.csv")
    export(pd.DataFrame(errors), folder / "error-differences.csv")
    print(
        pd.DataFrame(results)
        .query("group=='all' and series!='all eligible'")[
            ["series", "arm", "n", "hits", "false", "mae", "within_issue_auc"]
        ]
        .round(3)
        .to_string(index=False),
        flush=True,
    )
    if extra:
        # Windows overlap. Evaluate every remaining cutoff with >=12 months of history.
        other = [
            t
            for t in range(mh.period("2024-03"), mh.period("2026-08") + 1)
            if t % 12 != 4
        ]
        predictions = issue_set(cg, cg, wx, other)
        more = attach(*predictions, cg)
        export(more, folder / "other-origins.csv")
        scores(more, "other three months", results, errors)
        export(pd.DataFrame(results), folder / "scores.csv")
        export(pd.DataFrame(errors), folder / "error-differences.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=mh.HERE.parent / "data/raw/experiments/may-horizon"
    )
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.out, not args.quick)
