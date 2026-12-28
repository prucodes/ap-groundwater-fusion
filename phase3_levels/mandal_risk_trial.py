"""Exploratory field prioritisation. Separate from public alerts and depth estimates."""
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from mandal_trial import LOCAL, ROOT, WORK, dataset, reset_mandal_base, tm


def fit_risk(train, test, metres):
    if not len(train) or not len(test) or train.target_date.max() > test.date.min() or train.target.isna().any():
        raise ValueError("Invalid risk model cutoff")
    train, test = reset_mandal_base(train, test)
    for block in (train, test):
        block["hardRock"] = (block.aquifer_type == "hard_rock").astype(float)
        block["alluvial"] = (block.aquifer_type == "alluvial").astype(float)
    features = tm.NUM + LOCAL + ["hardRock", "alluvial"]
    label = (train.target - train.cur).round(6) >= metres
    if label.nunique() < 2:
        raise ValueError("Insufficient training events")
    reg = HistGradientBoostingClassifier(loss="log_loss", max_iter=110, max_leaf_nodes=16,
                                         min_samples_leaf=50, learning_rate=.075,
                                         l2_regularization=2, early_stopping=False, random_state=41)
    reg.fit(train[features], label)
    return test[["target_date", "mkey", "cur", "target"]].assign(
        probability=reg.predict_proba(test[features])[:, 1], frequency=label.mean(),
        lastTrainingTarget=train.target_date.max(), firstOrigin=test.date.min())


def allocate(frame, rank, percent, metres):
    """Choose by origin information. Outcomes are only consulted after selection."""
    if not np.isfinite(frame[rank]).all() or frame.duplicated(["target_date", "mkey"]).any():
        raise ValueError("Incomplete or duplicated queue")
    order = frame.sort_values(["target_date", rank, "mkey"], ascending=[True, False, True])
    groups = order.groupby("target_date")
    select = groups.cumcount() < np.ceil(groups.mkey.transform("size") * percent / 100)
    observed = order.target.notna()
    event = (order.target - order.cur).round(6) >= metres
    hits, total = int((select & event).sum()), int(event.sum())
    tested = int((select & observed).sum())
    return {"eligible": len(order), "observed": int(observed.sum()), "selected": int(select.sum()),
            "selectedAndObserved": tested, "events": total, "hits": hits,
            "recallPct": round(100 * hits / total, 2) if total else None,
            "precisionPct": round(100 * hits / tested, 2) if tested else None}


def evaluate(rows, pairs, metres):
    folds = []
    test = rows[rows.target_date.between(tm.ROLL_START, pairs.target_date.max())]
    for _, block in test.groupby(pd.PeriodIndex(test.target_date, freq="M").asfreq("Q")):
        train = tm.history_at_origin(rows[rows.target.notna()], block)
        folds.append(fit_risk(train, block, metres))
    full = pd.concat(folds, ignore_index=True)
    cases = full.dropna(subset=["target"]).merge(
        pairs[["target_date", "mkey", "target", "cur", "fixedShrink", "candidate", "direct"]],
        on=["target_date", "mkey"], how="outer", suffixes=("", "_ref"), validate="1:1")
    if not (np.allclose(cases.target, cases.target_ref) and np.allclose(cases.cur, cases.cur_ref)):
        raise ValueError("Point and risk trials have different outcomes")
    for col in ["fixedShrink", "candidate", "direct"]:
        cases[col + "Change"] = cases[col] - cases.cur
    label = (cases.target - cases.cur).round(6) >= metres
    scores = {"prevalence": round(float(label.mean()), 5),
              "averageProbability": round(float(cases.probability.mean()), 5),
              "brier": {k: round(float(((cases[k] - label) ** 2).mean()), 6)
                        for k in ("probability", "frequency")}}
    for pct in [10, 20]:
        scores[str(pct)] = {
            "matched": {k: allocate(cases, k, pct, metres)
                        for k in ("probability", "cur", "candidateChange", "directChange", "fixedShrinkChange")},
            "allOrigins": {k: allocate(full, k, pct, metres) for k in ("probability", "cur")}}
    return scores


if __name__ == "__main__":
    rows = dataset()
    pairs = pd.read_csv(WORK / "blends.csv")
    result = {"scope": "Exploratory, forecast fall in groundwater over three months. No alerts."}
    for metres in [2, 5]:
        result[str(metres)] = evaluate(rows, pairs, metres)
        print(metres, result[str(metres)]["10"]["allOrigins"], flush=True)
    (ROOT / "reports/mandal_risk_trial.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
