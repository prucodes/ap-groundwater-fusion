"""Evaluate the prespecified models. Statistics here describe historical simulations only."""
import json
import math

import numpy as np
import pandas as pd
import sklearn

from mandal_trial import BASE, DATA, ROOT, VERSION, WORK, MODELS, tm
from build_levels_engine import sha256
from series_quality import history_carried_forward


def bounds(past, future):
    """80% symmetric range from errors that would already have been observable."""
    if past.empty or past.target_date.max() > future.date.min():
        raise ValueError("Invalid calibration time")
    result = future.copy()
    residuals = (past.candidate - past.target).abs()
    result["radius"] = np.nan
    result["support"] = 0
    result["calibrationThrough"] = past.target_date.max()
    for (depth, season), group in result.groupby(["depth", "season"]):
        errors = residuals[(past.depth == depth) & (past.season == season)]
        if len(errors) < 150:
            errors = residuals[past.depth == depth]
        if len(errors) >= 150:
            rank = math.ceil(.8 * (len(errors) + 1))
            result.loc[group.index, "radius"] = np.partition(errors.to_numpy(), rank - 1)[rank - 1]
            result.loc[group.index, "support"] = len(errors)
    return result


def assess(data, predictor):
    err = data[predictor] - data.target
    if not len(data) or not np.isfinite(err).all():
        raise ValueError("Missing paired predictions")
    a = err.abs()
    r = {"n": len(err), "mae": a.mean(), "bias": err.mean(), "rmse": np.sqrt((err ** 2).mean()),
         "within1Pct": 100 * (a.round(6) <= 1).mean(), "within2Pct": 100 * (a.round(6) <= 2).mean(),
         "over5Pct": 100 * (a.round(6) > 5).mean()}
    if predictor == "candidate" and "radius" in data:
        width = data.radius.dropna()
        misses = (a.loc[width.index] - width).clip(lower=0)
        r["intervalCases"] = len(width)
        if len(width):
            r["coveragePct"] = 100 * (misses == 0).mean()
            r["meanWidth"] = 2 * width.mean()
            # Central interval score at alpha=.20, lower is better.
            r["intervalScore"] = (2 * width + 10 * misses).mean()
    return {k: int(v) if k in ("n", "intervalCases") else round(float(v), 4) for k, v in r.items()}


def paired_blocks(frame, reference, length=3, draws=5000):
    """Circular moving blocks. Resample entire months to keep common rainfall shocks together."""
    delta = (frame.candidate - frame.target).abs() - (frame[reference] - frame.target).abs()
    months = delta.groupby(frame.target_date).agg(["sum", "size"]).sort_index()
    # Retain gaps in the sampling frame rather than stitching non-adjacent months.
    calendar = pd.period_range(months.index[0], months.index[-1], freq="M").astype(str)
    months = months.reindex(calendar, fill_value=0)
    n = len(months)
    starts = np.random.default_rng(20261228).integers(n, size=(draws, math.ceil(n / length)))
    index = ((starts[..., None] + np.arange(length)) % n).reshape(draws, -1)[:, :n]
    counts = months["size"].to_numpy()[index].sum(axis=1)
    samples = months["sum"].to_numpy()[index].sum(axis=1)[counts > 0] / counts[counts > 0]
    return {"blockMonths": length, "deltaMaeM": round(float(delta.mean()), 4),
            "percentile95M": np.quantile(samples, [.025, .975]).round(4).tolist()}


def breakdown(frame, key):
    return {str(name): {"n": len(part), "series": int(part.mkey.nunique()),
                        "mae": {m: assess(part, m)["mae"] for m in MODELS},
                        "candidate": assess(part, "candidate")}
            for name, part in frame.groupby(key)}


def depth_audit():
    history = pd.read_csv(BASE / "apwrims/apwrims_gw_history.csv")
    history = history[~history.date.isin(history_carried_forward())]
    rejected = history[history.level_mbgl >= 60]
    recent = rejected[rejected.date >= tm.ROLL_START]
    return {"atLeast60": len(rejected), "atLeast200": int((rejected.level_mbgl >= 200).sum()),
            "inTestPeriod": len(recent), "seriesInTestPeriod": int(recent.mandal_uuid.nunique()),
            "latestMonth": history.date.max(),
            "inLatestMonth": int((rejected.date == history.date.max()).sum())}


def calibration_table(rolling):
    """Compress fixed out-of-time residuals to the quantiles the weekly trial needs."""
    if (rolling.lastTrainingTarget > rolling.date).any() or rolling.duplicated(["mkey", "target_date"]).any():
        raise ValueError("Invalid historical trial predictions")
    table = {"version": VERSION, "through": rolling.target_date.max(), "cells": {}}
    for (depth, season), group in rolling.groupby(["depth", "season"]):
        if len(group) < 150:
            group = rolling[rolling.depth == depth]
        n = len(group)
        if n < 150:
            continue
        err = group.target - group.candidate
        scaled = np.sort(err / np.sqrt(group.cur.clip(lower=1)))
        table["cells"][depth + "/" + season] = {
            "n": n, "radius": float(np.sort(err.abs())[math.ceil(.8 * (n + 1)) - 1]),
            "lower": min(0., float(scaled[math.floor(.1 * (n + 1)) - 1])),
            "upper": max(0., float(scaled[math.ceil(.9 * (n + 1)) - 1]))}
    return table


def report():
    rolling = pd.read_csv(WORK / "rolling.csv")
    spatial = pd.read_csv(WORK / "spatial.csv")
    evaluation = rolling[rolling.target_date >= tm.ROLL_START]
    out = pd.concat([bounds(rolling[rolling.target_date <= block.date.min()], block)
                     for _, block in evaluation.groupby("lastTrainingTarget")])
    if out.duplicated(["mkey", "target_date"]).any() or (out.lastTrainingTarget > out.date).any():
        raise ValueError("Duplicate scores or future labels")
    if set(zip(out.mkey, out.target_date)) != set(zip(spatial.mkey, spatial.target_date)):
        raise ValueError("Spatial and temporal cases differ")
    out["quarter"] = pd.PeriodIndex(out.target_date, freq="M").asfreq("Q").astype(str)
    out.to_csv(WORK / "paired.csv", index=False)
    files = ["apwrims/apwrims_gw_history.csv", "data/mandal_rain_history_chirps.csv",
             "data/mandal_rain_history.csv", "data/mandal_specific_yield.csv", "data/soil_moisture_monthly.json",
             "data/mandal_terrain.csv", "data/mandal_extraction_cgwb2024.csv",
             "data/mandal_series_discontinuities.csv", "mandal_trial.py", "score_mandal_trial.py",
             "build_levels_engine.py", "train_multihorizon.py"]
    summary = {
        "version": VERSION, "status": "research_only",
        "estimator": "Change in depth, absolute loss, 50% pooled and 50% specialist by initial depth",
        "sklearn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__,
        "sha256": {p: sha256(BASE / p) for p in files},
        "start": out.target_date.min(), "end": out.target_date.max(), "months": int(out.target_date.nunique()),
        "series": int(out.mkey.nunique()), "depthScreen": depth_audit(),
        "rolling": {m: assess(out, m) for m in MODELS},
        "fixedSpatial": {m: assess(spatial, m) for m in MODELS},
        "folds": breakdown(spatial, "fold"), "depth": breakdown(out, "depth"),
        "terrain": breakdown(out, "aquifer_type"), "district": breakdown(out, "district"),
        "season": breakdown(out, "season"), "quarter": breakdown(out, "quarter"),
        "paired": {m: [paired_blocks(out, m, n) for n in (3, 6, 12)] for m in MODELS[:-1]},
        "deepPaired": {m: paired_blocks(out[out.depth == "20plus"], m) for m in ("cur", "direct")},
    }
    (DATA / "trial_calibration.json").write_text(json.dumps(calibration_table(rolling), indent=2, allow_nan=False) + "\n")
    target = ROOT / "reports/mandal_trial.json"
    target.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    for name in ("rolling", "fixedSpatial", "depthScreen", "paired"):
        print(name, summary[name])


if __name__ == "__main__":
    report()
