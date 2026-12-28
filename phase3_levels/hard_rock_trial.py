"""Research-only hard-rock depth and event models. No writes to the application."""

import json

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from mandal_trial import ROOT, WORK, tm, dataset, LOCAL, reset_mandal_base
from score_mandal_trial import paired_blocks

VERSION = "rock-change-1"
OUT = WORK / "rock"
KEY = ["mkey", "date", "target_date"]
EXTRA = [
    "startAnomaly",
    "normalEndGap",
    "swing",
    "fallRate",
    "dryGap",
    "acceleration",
    "peerMove",
    "peerDifference",
    "peerAnomaly",
    "peerRain",
]
FEATURES = tm.NUM + LOCAL + EXTRA
ARMS = ["candidate", "cur", "rock", "midpoint"]
RANK = ["candidateMove", "rockMove", "fallRateRank", "eventScore"]


def features(rows):
    d = rows.sort_values(["mkey", "date"]).copy().reset_index(drop=True)
    if (
        d.duplicated(["mkey", "date"]).any()
        or not ((pd.PeriodIndex(d.date, freq="M") + 3).astype(str) == d.target_date).all()
    ):
        raise ValueError("Inconsistent origins")
    keys = [d.mkey, d.date.str[-2:]]

    # A target 3 months from an earlier year's same calendar origin precedes this origin.
    def prior(values, method):
        grouped = values.groupby(keys)
        result = getattr(grouped.expanding(min_periods=2), method)().reset_index(level=[0, 1], drop=True)
        return result.reindex(d.index).groupby(keys).shift(1)

    move = d.target - d.cur
    d["startAnomaly"] = d.cur - prior(d.cur, "median")
    d["normalEndGap"] = prior(d.target, "median") - d.cur
    d["swing"] = prior(move, "std")
    d["fallRate"] = prior((move.round(6) >= 2).astype(float).where(move.notna()), "mean")
    d["dryGap"] = d.rain_12m - prior(d.rain_12m, "median")
    d["acceleration"] = d.delta1 - (d.delta3 - d.delta1) / 2
    # Same-month measurements only. Never select peers on future availability.
    for c in EXTRA[-4:]:
        d[c] = np.nan
    for _, group in d.groupby(["date", "aquifer_type"]):
        if len(group) < 4:
            continue
        xy = group[["lat", "lon"]].to_numpy() * [111.0, 106.0]
        dist, ind = cKDTree(xy).query(xy, k=min(11, len(group)))
        good = (dist > 0) & (dist <= 75)
        for field, name in [
            ("delta3", "peerMove"),
            ("startAnomaly", "peerAnomaly"),
            ("rainDeviation", "peerRain"),
        ]:
            values = pd.DataFrame(group[field].to_numpy()[ind]).where(good)
            d.loc[group.index, name] = values.median(axis=1).where(values.count(axis=1) >= 3).to_numpy()
    d["peerDifference"] = d.delta3 - d.peerMove
    return d


def fit(train, test, hard=True):
    if (
        train.empty
        or test.empty
        or train.target_date.max() > test.date.min()
        or train.target.isna().any()
        or (train.date >= test.date.min()).any()
    ):
        raise ValueError("Bad training cutoff")
    if hard and (not train.aquifer_type.eq("hard_rock").all() or not test.aquifer_type.eq("hard_rock").all()):
        raise ValueError("Unexpected aquifer")
    tr, te = reset_mandal_base(train, test)
    columns = list(FEATURES)
    if not hard:
        for block in (tr, te):
            block["rockFlag"] = (block.aquifer_type == "hard_rock").astype(float)
            block["alluvium"] = (block.aquifer_type == "alluvial").astype(float)
        columns += ["rockFlag", "alluvium"]
    args = dict(
        max_iter=100,
        max_leaf_nodes=12,
        min_samples_leaf=40,
        learning_rate=0.065,
        l2_regularization=3,
        early_stopping=False,
        random_state=41,
    )
    y = tr.target - tr.cur
    event = y.round(6) >= 2
    if event.nunique() != 2:
        raise ValueError("Inadequate event history")
    clf = HistGradientBoostingClassifier(**args).fit(tr[columns], event)
    calls = te[KEY + ["district", "mandal", "cur", "depth", "season", "aquifer_type", "target"]].copy()
    calls["eventScore"] = clf.predict_proba(te[columns])[:, 1]
    calls["fallRateRank"] = te.fallRate.fillna(event.mean())
    calls["frequency"] = event.mean()
    calls["trainedThrough"] = tr.target_date.max()
    if hard:
        reg = HistGradientBoostingRegressor(loss="absolute_error", **args).fit(tr[columns], y)
        calls["rockMove"] = reg.predict(te[columns])
        calls["rock"] = te.cur + calls.rockMove
    return calls


def selected(d, field, fraction):
    if (
        not d.index.is_unique
        or not np.isfinite(d[field]).all()
        or d.duplicated(["mkey", "target_date"]).any()
    ):
        raise ValueError("Rank needs distinct cases and finite scores")
    ordered = d.sort_values([field, "mkey"], ascending=[False, True])
    group = ordered.groupby("target_date")
    keep = group.cumcount() < np.ceil(group.mkey.transform("size") * fraction)
    return keep.reindex(d.index)


def counts(mask, event):
    hits = int((mask & event).sum())
    return dict(
        selected=int(mask.sum()),
        hits=hits,
        missed=int(event.sum()) - hits,
        falseAlarms=int(mask.sum()) - hits,
        precision=round(hits / int(mask.sum()), 4) if mask.any() else None,
        recall=round(hits / int(event.sum()), 4) if event.any() else None,
    )


def score(d, ci=False):
    if d.empty:
        return None
    if d[ARMS + ["target"]].isna().any().any() or (d.trainedThrough > d.date).any():
        raise ValueError("Unmatched predictions")
    event = (d.target - d.cur).round(6) >= 2
    stats = dict(
        n=len(d), events=int(event.sum()), series=int(d.mkey.nunique()), months=int(d.target_date.nunique())
    )
    for arm in ARMS:
        e = d[arm] - d.target
        stats[arm] = dict(
            mae=round(float(e.abs().mean()), 5),
            bias=round(float(e.mean()), 5),
            within1=int((e.abs() <= 1).sum()),
            over5=int((e.abs() > 5).sum()),
            onFallsMAE=round(float(e[event].abs().mean()), 4) if event.any() else None,
            threshold=counts((d[arm] - d.cur).round(6) >= 2, event),
        )
        if ci and arm in ["rock", "midpoint"]:
            z = d.assign(base=d.candidate, candidate=d[arm])
            stats[arm]["paired"] = [paired_blocks(z, "base", n) for n in (3, 6, 12)]
    stats["brier"] = {
        k: round(float(((d[k] - event) ** 2).mean()), 5) for k in ["frequency", "eventScore", "fallRateRank"]
    }
    for pct in [10, 20]:
        stats[str(pct)] = {col: counts(selected(d, col, pct / 100), event) for col in RANK}
    return stats


def attach(scores, reference):
    out = scores.merge(
        reference[KEY + ["candidate", "target", "cur"]], on=KEY, suffixes=("", "_ref"), validate="1:1"
    )
    if (
        len(scores) != len(out)
        or not np.allclose(out.cur, out.cur_ref)
        or not np.allclose(out.target, out.target_ref)
    ):
        raise ValueError("Reference predictions differ")
    out["candidateMove"] = out.candidate - out.cur
    out["midpoint"] = (out.candidate + out.rock) / 2
    return out


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = features(dataset())
    hard = rows[rows.aquifer_type == "hard_rock"]
    observed = rows[rows.target.notna()]
    rock = hard[hard.target.notna()]
    ref = pd.read_csv(WORK / "rolling.csv")
    history, pool = [], []
    windows = rows[rows.target_date.between("2018-01", ref.target_date.max())]
    for quarter, block in windows.groupby(pd.PeriodIndex(windows.target_date, freq="M").asfreq("Q")):
        if str(quarter) < "2024Q1" and quarter.quarter not in (3, 4):
            continue
        if not block.target.notna().any():
            continue
        train = tm.history_at_origin(observed, block)
        test = block[block.aquifer_type == "hard_rock"]
        if test.empty:
            continue
        print(quarter, len(train), len(test), flush=True)
        history.append(fit(train[train.aquifer_type == "hard_rock"], test))
        if quarter.quarter in (3, 4):
            month = block[block.target_date.str[-2:].isin(["08", "11"])]
            if len(month):
                pool.append(fit(train, month, False))
    all_scores = pd.concat(history, ignore_index=True)
    paired = attach(all_scores.dropna(subset=["target"]), ref)
    paired.to_csv(OUT / "rolling.csv", index=False)
    pd.concat(pool, ignore_index=True).to_csv(OUT / "pooled.csv", index=False)
    recent = paired[paired.target_date >= tm.ROLL_START]
    full = all_scores[all_scores.target_date >= tm.ROLL_START]
    test = rock[rock.target_date >= tm.ROLL_START]
    tr = tm.history_at_origin(rock, rows[rows.target_date >= tm.ROLL_START])
    spatial = []
    for i in range(4):
        held = sorted(set(rows.district))[i::4]
        train, te = tr[~tr.district.isin(held)], test[test.district.isin(held)]
        if set(train.mkey) & set(te.mkey):
            raise ValueError("District overlap")
        spatial.append(fit(train, te).assign(fold=i))
    space = attach(pd.concat(spatial, ignore_index=True), pd.read_csv(WORK / "spatial.csv"))
    space.to_csv(OUT / "spatial.csv", index=False)
    if len(recent) != len(test) or set(map(tuple, recent[KEY].values)) != set(map(tuple, space[KEY].values)):
        raise ValueError("Sample mismatch")
    result = dict(
        version=VERSION,
        scope="Earlier observations only. No release or alerts.",
        rolling=score(recent, True),
        unseenDistricts=score(space),
        season={k: score(z) for k, z in recent.groupby("season")},
        depth={k: score(z) for k, z in recent.groupby("depth")},
        year={k: score(z) for k, z in recent.groupby(recent.target_date.str[:4])},
        allOrigins={},
    )
    for pct in [10, 20]:
        sel = selected(full, "eventScore", pct / 100)
        known = full.target.notna()
        result["allOrigins"][pct] = dict(
            eligible=len(full),
            chosen=int(sel.sum()),
            evaluated=counts(sel[known], (full.target - full.cur)[known].round(6) >= 2),
        )
    (ROOT / "reports/hard_rock_trial.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(result["rolling"], flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
