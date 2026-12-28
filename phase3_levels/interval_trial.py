"""Exploratory alternative after the first coverage audit. Keep both scores."""
import json
import math
import numpy as np
import pandas as pd

from mandal_trial import WORK, ROOT, tm


def unequal_bounds(past, future):
    """Separate shallower/deeper tails, scaled by starting depth. No test residuals."""
    if past.empty or past.target_date.max() > future.date.min():
        raise ValueError("Calibration outcomes are in the future")
    def scale(x):
        return np.sqrt(x.cur.clip(lower=1))
    residual = (past.target - past.candidate) / scale(past)
    result = future.copy()
    result["low"] = np.nan
    result["high"] = np.nan
    result["support"] = 0
    for (depth, season), group in future.groupby(["depth", "season"]):
        values = residual[(past.depth == depth) & (past.season == season)]
        if len(values) < 150:
            values = residual[past.depth == depth]
        if len(values) < 150:
            continue
        n = len(values)
        lo, hi = np.sort(values)[[math.floor(.1 * (n + 1)) - 1, math.ceil(.9 * (n + 1)) - 1]]
        result.loc[group.index, "low"] = (group.candidate + min(lo, 0) * scale(group)).clip(lower=0)
        result.loc[group.index, "high"] = group.candidate + max(hi, 0) * scale(group)
        result.loc[group.index, "support"] = n
    return result


def score(frame):
    if not frame.target.between(0, 60).all() or frame[["low", "high"]].isna().any().any():
        raise ValueError("Incomplete historical range")
    width = frame.high - frame.low
    misses = (frame.low - frame.target).clip(lower=0) + (frame.target - frame.high).clip(lower=0)
    return {"n": len(frame), "coveragePct": round(float((misses == 0).mean()) * 100, 3),
            "meanWidth": round(float(width.mean()), 4),
            "intervalScore": round(float((width + 10 * misses).mean()), 4)}


if __name__ == "__main__":
    data = pd.read_csv(WORK / "rolling.csv")
    results = pd.concat([unequal_bounds(data[data.target_date <= g.date.min()], g)
                         for _, g in data[data.target_date >= tm.ROLL_START].groupby("lastTrainingTarget")])
    report = {"status": "post-hoc sensitivity only", "all": score(results),
              "depth": {k: score(g) for k, g in results.groupby("depth")}}
    (ROOT / "reports/mandal_interval_trial.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)
