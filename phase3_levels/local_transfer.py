"""Additional May tests. Learn from long AP records, transfer to CGWB without using future labels."""

import json
import pandas as pd
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from local_forecast import (
    BASE,
    BKEY,
    HERE,
    observations,
    window,
    history,
    period,
    fit_window,
)
from series_quality import history_carried_forward


def state():
    records = json.loads(
        (HERE.parent / "app/data/mandal_groundwater_records_v2.json").read_bytes()
    )["records"]
    rows = [
        (codes[0], i)
        for i, r in enumerate(records)
        if len(codes := r["identity"]["joinedSourceSeriesIds"]) == 1
    ]
    ids = pd.DataFrame(rows, columns=["mandal_uuid", "boundary"])
    ids = ids[~ids.mandal_uuid.duplicated(False)]
    x = pd.read_csv(HERE / "apwrims/apwrims_gw_history.csv")
    x = x[
        x.level_mbgl.between(0, 60, inclusive="neither")
        & ~x.date.isin(history_carried_forward())
    ]
    x = x.merge(ids, on="mandal_uuid", validate="m:1")
    return x.rename(
        columns={"date": "month", "mandal_uuid": "site", "level_mbgl": "depth"}
    ).assign(completion="state")


def regress(train, test, cols):
    fit = HistGradientBoostingRegressor(
        loss="absolute_error",
        max_leaf_nodes=12,
        l2_regularization=5.0,
        max_iter=75,
        min_samples_leaf=40,
        learning_rate=0.065,
        early_stopping=False,
        random_state=31,
    )
    fit.fit(train[cols], train.move)
    return np.maximum(-test.depth, fit.predict(test[cols]))


def transfer(train, test, cutoff):
    cols = BASE + [c for c in train if c.startswith("frac_")] + ["rock_share"]
    predictions = test[test.origin == cutoff].copy()
    for kind, rows in train[
        (train.target <= cutoff)
        & train.move.notna()
        & (train.origin >= period("2014-04"))
    ].groupby("completion"):
        predictions[kind + "_transfer"] = regress(rows, predictions, cols)
    # Telemetry does not disclose completion. Do not pick the better depth after the event.
    predictions["average_transfer"] = (
        predictions.shallow_transfer + predictions.deep_transfer
    ) / 2
    predictions["consensus"] = (
        predictions[["average_transfer", "state_transfer"]]
        .assign(hold=0.0)
        .median(axis=1)
    )
    return predictions


def run(folder):
    with threadpool_limits(limits=1):
        ap = window(history(observations("ap")), 3)
        cg = window(history(observations("cg")), 3)
        government = window(history(state()), 3)
        inputs = pd.concat([ap, government], ignore_index=True)
        years = [2024, 2025, 2026]
        keys = [
            "shallow_transfer",
            "deep_transfer",
            "state_transfer",
            "average_transfer",
            "consensus",
        ]
        results = []
        ap_results = []
        for year in years:
            cut = period(f"{year}-05")
            z = transfer(inputs, cg, cut)
            results.append(
                z.groupby(BKEY, as_index=False)[keys].median().assign(year=year)
            )
            test = (
                fit_window(government, cut, ablate=True, full=False)
                .drop(columns="mapped")
                .rename(columns={"without_map": "control", "estimate": "mapped"})
            )
            ap_results.append(
                test.assign(year=year)[
                    ["boundary", "year", "rock_share", "actual", "control", "mapped"]
                ]
            )
        match = pd.read_csv(folder / "matched.csv")
        merged = match.merge(
            pd.concat(results), on=["boundary", "year"], validate="1:1", how="left"
        )
        if merged[keys].isna().any().any():
            raise ValueError("Missing transfer prediction")
        merged.to_csv(folder / "transfer.csv", index=False, float_format="%.6f")
        gov = pd.concat(ap_results).dropna()
        gov.to_csv(folder / "ap-state.csv", index=False, float_format="%.6f")
        for label, d in [
            ("all", merged),
            ("hard", merged[merged.aquifer_type == "hard_rock"]),
        ]:
            print(
                label,
                [
                    (
                        c,
                        round((d[c] - d.cgwb_change_m).abs().mean(), 3),
                        int(((d[c] >= 2) & d.event).sum()),
                        int(((d[c] >= 2) & ~d.event).sum()),
                    )
                    for c in keys
                ],
            )
        for label, d in [("AP", gov), ("AP rock", gov[gov.rock_share >= 0.5])]:
            print(
                label,
                len(d),
                "hold",
                d.actual.abs().mean(),
                "control",
                (d.actual - d.control).abs().mean(),
                "map",
                (d.actual - d.mapped).abs().mean(),
            )


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/local"
    )
    run(parser.parse_args().out)
