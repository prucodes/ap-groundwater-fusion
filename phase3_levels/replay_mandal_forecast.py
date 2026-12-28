"""Secondary sensitivity check of published blend mechanics. Never changes public model files.

The 0.65 seasonal coefficient was learned in Nov 2026. Applying it to earlier
years is an explicitly retrospective comparator, not prospective validation.
The unshrunk replay uses no fitted adjustment from the future.
"""
import json
import numpy as np
import pandas as pd

import build_forecast as bf
from mandal_trial import WORK, ROOT, dataset, reset_mandal_base, tm
from score_mandal_trial import assess, paired_blocks


def replay(train, test):
    # Hold a year back for blend fitting and leave the three-month label gap.
    split = sorted(train.target_date.unique())[-12]
    cal = train[train.target_date >= split]
    early, cal = reset_mandal_base(tm.history_at_origin(train, cal), cal)
    lower, point, upper = bf.predict_quantiles(bf.fit_quantiles(early), cal)
    anchor = cal.seasonal_base.to_numpy()
    usable = bf.credible_anchor(anchor, lower, upper)
    weights = bf.blend_weights(cal.target.to_numpy(), anchor, point, usable)
    lower, point, upper = bf.apply_blend(weights, anchor, lower, point, upper, cal.cur.to_numpy(), usable)
    offsets = bf.conformal_offsets(cal.target.to_numpy(), lower, upper, cal.aquifer_type.to_numpy())
    offsets = {key: max(0, value) for key, value in offsets.items()}
    train, test = reset_mandal_base(train, test)
    lower, point, upper = bf.predict_quantiles(bf.fit_quantiles(train), test)
    anchor = test.seasonal_base.to_numpy()
    lower, point, upper = bf.apply_blend(weights, anchor, lower, point, upper, test.cur.to_numpy(),
                                         bf.credible_anchor(anchor, lower, upper))
    lower, upper = bf.apply_conformal(offsets, lower, upper, test.aquifer_type.to_numpy())
    lo, moved, hi, _ = bf.apply_shrink(bf.load_shrink(), test.target_date.to_numpy(), test.cur.to_numpy(),
                                        lower, point, upper)
    return test[["mkey", "target_date"]].assign(blend=point, fixedShrink=moved, low=lo, high=hi)


def series_audit(pairs):
    """Descriptive rolling scores per stable ID, preserving sample sizes and units."""
    if pairs.duplicated(["mkey", "target_date"]).any():
        raise ValueError("Duplicate series-month")
    models = {"cur": "no_change", "seasonal_base": "last_year", "direct": "direct",
              "local": "local", "blend": "replay", "fixedShrink": "retrospective_fixed_replay",
              "candidate": "candidate"}
    if not np.isfinite(pairs[[*models, "target", "radius"]]).all().all():
        raise ValueError("Incomplete comparison")
    data = pairs.copy()
    metrics = {"target_date": ["min", "max", "size"]}
    for key, label in models.items():
        col = label + "_mae_m"
        data[col] = (data[key] - data.target).abs()
        metrics[col] = ["mean"]
    absolute = data.candidate_mae_m
    data["candidate_bias_m"] = data.candidate - data.target
    data["within_1m_pct"] = 100 * (absolute.round(6) <= 1)
    data["within_2m_pct"] = 100 * (absolute.round(6) <= 2)
    data["over_5m_pct"] = 100 * (absolute.round(6) > 5)
    data["coverage_80_pct"] = 100 * (absolute <= data.radius)
    data["mean_width_m"] = 2 * data.radius
    for col in ("candidate_bias_m", "within_1m_pct", "within_2m_pct", "over_5m_pct",
                "coverage_80_pct", "mean_width_m"):
        metrics[col] = ["mean"]
    result = data.groupby(["district", "mandal", "mkey"], dropna=False).agg(metrics)
    result.columns = ["first_target", "last_target", "months", *list(metrics)[1:]]
    return result.reset_index()


def drop_check(frame, model, metres):
    """Screening stress test. Deeper below ground means a fall in the water table."""
    observed = (frame.target - frame.cur).round(6) >= metres
    alert = (frame[model] - frame.cur).round(6) >= metres
    hits = int((observed & alert).sum())
    actual, predicted = int(observed.sum()), int(alert.sum())
    return {"observed": actual, "alerts": predicted, "hits": hits,
            "missed": actual - hits, "falseAlarms": predicted - hits,
            "recallPct": round(100 * hits / actual, 2) if actual else None,
            "precisionPct": round(100 * hits / predicted, 2) if predicted else None}


def sensitivity(frame):
    """Post-hoc checks. No refitting and no threshold selection."""
    audit = series_audit(frame)
    result = {"status": "Exploratory only. Falls are measured from the origin, in metres.",
              "series": len(audit), "minMonths": int(audit.months.min()),
              "maxMonths": int(audit.months.max()), "meanAcrossSeries": {}, "candidateWins": {}}
    for col in audit.filter(like="_mae_m"):
        result["meanAcrossSeries"][col] = round(float(audit[col].mean()), 4)
        if col != "candidate_mae_m":
            result["candidateWins"][col] = int((audit[col] > audit.candidate_mae_m).sum())
    models = ["seasonal_base", "direct", "local", "fixedShrink", "candidate"]
    result["falls"] = {str(k): {m: drop_check(frame, m, k) for m in models} for k in [1, 2, 5]}
    result["years"] = {k: {m: assess(g, m)["mae"] for m in models}
                       for k, g in frame.groupby(frame.target_date.str[:4])}
    return result


def main():
    rows = dataset().dropna(subset=["target"])
    folds = []
    for cut in pd.period_range(tm.ROLL_START, rows.target_date.max(), freq="3M"):
        test = rows[(rows.target_date >= str(cut)) & (rows.target_date < str(cut.asfreq("M", "start") + 3))]
        if test.empty:
            continue
        print("Replaying", cut, len(test), flush=True)
        folds.append(replay(tm.history_at_origin(rows, test), test))
    pairs = pd.read_csv(WORK / "paired.csv")
    matched = pairs.merge(pd.concat(folds), on=["mkey", "target_date"], how="left", validate="1:1")
    matched.to_csv(WORK / "blends.csv", index=False)
    series_audit(matched).to_csv(WORK / "by_series.csv", index=False, encoding="utf-8-sig", float_format="%.5f")
    result = {"scope": "Secondary sensitivity only. The fixed seasonal weight was learned in November 2026.",
              "shrink": {k: bf.load_shrink()[k] for k in ["weight", "learnedAt", "monsoonMonths"]}}
    for name, subset in [("all", matched), ("deep", matched[matched.depth == "20plus"])]:
        score = {m: assess(subset, m) for m in ["blend", "fixedShrink", "candidate"]}
        score["paired"] = {m: paired_blocks(subset, m) for m in ["blend", "fixedShrink"]}
        score["fixedShrinkCoveragePct"] = round(float(100 * subset.target.between(subset.low, subset.high).mean()), 3)
        score["fixedShrinkMeanWidth"] = round(float((subset.high - subset.low).mean()), 4)
        penalty = (subset.low - subset.target).clip(lower=0) + (subset.target - subset.high).clip(lower=0)
        score["fixedShrinkIntervalScore"] = round(float((subset.high - subset.low + 10 * penalty).mean()), 4)
        result[name] = score
    (ROOT / "reports/mandal_trial_replay.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    (ROOT / "reports/mandal_trial_stress.json").write_text(
        json.dumps(sensitivity(matched), indent=2, allow_nan=False) + "\n")
    print(result["all"]["paired"])


if __name__ == "__main__":
    main()
