"""Prospective shadow candidate and chronological, paired evaluation. See docs/reviews/mandal-validation-protocol.md."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import train_multihorizon as tm
from build_levels_engine import build_frame, reset_mandal_base

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
ROOT = BASE.parent
WORK = ROOT / "data/raw/experiments/mandal_trial"
VERSION = "change-by-depth-1"
DEPTHS = ("under5", "5to10", "10to20", "20plus")
MODELS = ("cur", "seasonal_base", "direct", "pooled", "local", "candidate")
LOCAL = ["delta1", "delta3", "delta12", "seasonalGap", "rainDeviation",
         "terrainElevation", "terrainSlope", "extractionStage", "irrigationDraft"]
KEYS = ["mkey", "district", "mandal", "date", "target_date", "cur", "seasonal_base",
        "target", "depth", "season", "aquifer_type"]


def enrich(df):
    """Only values observed by this origin. Static joins require unique district AND place."""
    df = df.copy()
    df["depth"] = np.array(DEPTHS)[np.searchsorted([5, 10, 20], df.cur, side="right")]
    month = df.target_date.str[5:].astype(int)
    df["season"] = np.select([month.between(6, 9), month.between(10, 12)],
                             ["Jun-Sep", "Oct-Dec"], default="Jan-May")
    for n in (1, 3, 12):
        df[f"delta{n}"] = df.cur - df[f"lag{n}"]
    df["seasonalGap"] = df.seasonal_base - df.cur
    df = df.sort_values(["mkey", "date"]).reset_index(drop=True)
    # Compare to earlier years at the same site and calendar month. No future normals.
    groups = df.groupby(["mkey", df.date.str[5:]]).rain_3m
    prior = (groups.cumsum() - df.rain_3m) / (groups.transform(lambda v: v.notna().cumsum()) - 1).clip(lower=1)
    df["rainDeviation"] = (df.rain_3m - prior).where(groups.cumcount() >= 2)
    key = (df.district + "|" + df.mandal).str.upper().str.strip()
    key = key.where(df.groupby(key).mkey.transform("nunique") == 1)
    terrain = pd.read_csv(DATA / "mandal_terrain.csv").set_index("mandal_id")
    terrain = terrain[~terrain.index.duplicated(keep=False)]
    df["terrainElevation"] = key.map(terrain.elevation_m)
    df["terrainSlope"] = key.map(terrain.slope_deg)
    extraction = pd.read_csv(DATA / "mandal_extraction_cgwb2024.csv")
    extraction.index = (extraction.district + "|" + extraction.mandal).str.upper().str.strip()
    extraction = extraction[~extraction.index.duplicated(keep=False)]
    # This 2024 assessment first entered this repository in July 2026.
    # Do not backcast it. It may be uninformative until more outcomes accrue.
    known = key.where(df.date >= "2026-08")
    df["extractionStage"] = known.map(extraction.stage_pct)
    df["irrigationDraft"] = known.map(extraction.irrigation_ham)
    return df


def dataset():
    full = build_frame(model_inputs=False)
    # Do not require the future target itself to be an eligible model input.
    # The outcome may be measured even though a lag in that future month is absent.
    rows = full.dropna(subset=["lat", "lon", "lag1", "lag12"]).copy()
    lookup = full.set_index(["mkey", "date"]).level_mbgl
    dates = pd.PeriodIndex(rows.date, freq="M") + 3
    rows["target_date"] = dates.astype(str)
    rows["cur"] = rows.level_mbgl
    for col, offset in [("target", 0), ("seasonal_base", -12)]:
        keys = pd.MultiIndex.from_arrays([rows.mkey, (dates + offset).astype(str)])
        rows[col] = lookup.reindex(keys).to_numpy()
    rows["tgt_sin"] = np.sin(2 * np.pi * (dates.month - 1) / 12)
    rows["tgt_cos"] = np.cos(2 * np.pi * (dates.month - 1) / 12)
    rows = enrich(tm.add_soil(tm.add_climatology(rows)))
    return rows.dropna(subset=["seasonal_base"]).reset_index(drop=True)


def fit_change(train, test, columns):
    # Tree depth and loss fixed before evaluation. Model the change, anchored to today's reading.
    reg = HistGradientBoostingRegressor(loss="absolute_error", max_iter=110, max_leaf_nodes=16,
                                        min_samples_leaf=30, learning_rate=.075,
                                        l2_regularization=2, early_stopping=False, random_state=41)
    reg.fit(train[columns], train.target - train.cur)
    return test.cur.to_numpy() + reg.predict(test[columns])


def predict(train, test, compare=True):
    if train.target_date.max() > test.date.min():
        raise ValueError("Training extends past the first prediction origin")
    train, test = reset_mandal_base(train, test)
    result = test[KEYS].copy()
    base = list(tm.NUM) + ["hardRock", "alluvial"]
    for data in (train, test):
        data["hardRock"] = (data.aquifer_type == "hard_rock").astype(float)
        data["alluvial"] = (data.aquifer_type == "alluvial").astype(float)
    if compare:
        reference = tm.est().fit(train[tm.NUM + tm.CAT], train.target)
        result["direct"] = reference.predict(test[tm.NUM + tm.CAT])
        result["pooled"] = fit_change(train, test, base)
    columns = base + LOCAL
    result["local"] = fit_change(train, test, columns)
    result["candidate"] = result.local
    for depth in DEPTHS:
        group = train[train.depth == depth]
        mask = test.depth == depth
        if len(group) >= 500 and mask.any():
            specific = fit_change(group, test[mask], columns)
            result.loc[mask, "candidate"] = .5 * (specific + result.loc[mask, "local"])
    result["lastTrainingTarget"] = train.target_date.max()
    return result


def trials(rows):
    rows = rows[rows.target.notna()]
    for cut in pd.period_range("2018-01", rows.target_date.max(), freq="3M"):
        test = rows[(rows.target_date >= str(cut)) & (rows.target_date < str(cut.asfreq("M", "start") + 3))]
        if test.empty:
            continue
        train = tm.history_at_origin(rows, test)
        print(cut, "history through", train.target_date.max(), "cases", len(test), flush=True)
        yield predict(train, test, compare=str(cut) >= tm.ROLL_START)


def transfer(rows):
    """Each district held out once. Fixed chronological split, measured lags allowed."""
    rows = rows[rows.target.notna()]
    test = rows[rows.target_date >= tm.ROLL_START]
    train = tm.history_at_origin(rows, test)
    districts = sorted(set(rows.district))
    for fold in range(4):
        outside = districts[fold::4]
        candidate = train[~train.district.isin(outside)]
        unseen = test[test.district.isin(outside)]
        if set(candidate.mkey) & set(unseen.mkey):
            raise ValueError("A held-out series also occurs in training")
        print("District fold", fold, len(unseen), flush=True)
        yield predict(candidate, unseen).assign(fold=fold)


if __name__ == "__main__":
    WORK.mkdir(exist_ok=True, parents=True)
    inputs = dataset()
    print("Eligible origins", len(inputs), "static matches", inputs.terrainSlope.count(), flush=True)
    for name, run in (("rolling", trials), ("spatial", transfer)):
        scores = pd.concat(run(inputs), ignore_index=True)
        scores.to_csv(WORK / (name + ".csv"), index=False)
        test = scores[scores.target_date >= tm.ROLL_START]
        print(name, len(test), test[list(MODELS)].sub(test.target, axis=0).abs().mean(), flush=True)
