"""Historical area sensitivity on matched sources only. No model writes."""

import json
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from hard_rock_trial import OUT, ROOT, tm
from score_mandal_trial import paired_blocks

BASE = ["cur", "rockMove", "eventScore", "sin", "cos"]
AREA = ["tubewell", "canal", "wellShare"]


def name(x):
    return x.str.upper().str.replace("[^A-Z0-9]", "", regex=True)


def align(predictions, areas):
    a = areas[
        (areas.year == "2019-20") & (areas.season == "Annual") & (areas.sourceDistrict == "Ananthapuramu")
    ].copy()
    a["place"] = name(a.mandal)
    a["wellShare"] = (a.tubewell + a.dug) / a.gross.where(a.gross > 0)
    d = predictions[
        (predictions.date >= "2022-04")
        & predictions.district.str.upper().isin(["ANANTHAPURAMU", "SRI SATHYA SAI"])
    ].copy()
    d["place"] = name(d.mandal)
    unique = (d.groupby("place").mkey.transform("nunique") == 1) & (
        d.groupby("mkey").place.transform("nunique") == 1
    )
    return d[unique].merge(a[~a.place.duplicated(False)][["place"] + AREA], on="place", validate="m:1")


def fit(train, test, columns):
    if train.target_date.max() > test.date.min() or train.empty or (train.date < "2022-04").any():
        raise ValueError("Invalid historical alignment")
    model = HistGradientBoostingRegressor(
        loss="absolute_error",
        max_iter=40,
        min_samples_leaf=30,
        max_leaf_nodes=5,
        learning_rate=0.05,
        early_stopping=False,
        l2_regularization=2,
        random_state=41,
    )
    model.fit(train[columns], train.target - train.rock)
    return test.rock + model.predict(test[columns])


def run():
    d = align(pd.read_csv(OUT / "rolling.csv"), pd.read_csv(OUT / "irrigation_areas.csv"))
    angle = pd.PeriodIndex(d.target_date, freq="M").month * 2 * np.pi / 12
    d["sin"] = np.sin(angle)
    d["cos"] = np.cos(angle)
    later = d[d.target_date >= tm.ROLL_START].copy()
    for _, block in later.groupby(pd.PeriodIndex(later.target_date, freq="M").asfreq("Q")):
        train = tm.history_at_origin(d, block)
        for col, features in [("without", BASE), ("withArea", BASE + AREA)]:
            later.loc[block.index, col] = fit(train, block, features)
    if later[["without", "withArea"]].isna().any().any():
        raise ValueError("Unpaired predictions")

    def error(x):
        return {
            col: round(float((x[col] - x.target).abs().mean()), 5)
            for col in ["cur", "candidate", "rock", "without", "withArea"]
        }

    report = dict(
        scope="Post hoc comparison of residual fits. Irrigated area in 2019-20, no flow data.",
        series=later.mkey.nunique(),
        cases=len(later),
        months=later.target_date.nunique(),
        mae=error(later),
        years={k: error(x) for k, x in later.groupby(later.target_date.str[:4])},
        delta=[paired_blocks(later.assign(candidate=later.withArea), "without", n) for n in [3, 6, 12]],
    )
    (ROOT / "reports/irrigation_sensitivity.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    print(report)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
