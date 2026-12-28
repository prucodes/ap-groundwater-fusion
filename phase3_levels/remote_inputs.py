"""Research only. Matched input ablations for the existing 3-month change model."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import build_nwdp as nw
from mandal_trial import ROOT, WORK, DEPTHS, LOCAL, dataset, fit_change, reset_mandal_base, tm
from score_mandal_trial import paired_blocks
from validate_nwdp import site_changes

CUTOFF = "2014-06"
WELLS = ["legacyDepth", "legacyRange", "legacyMove", "legacySpread"]
MAPS = ["commandPct", "canalMapped"]
ARMS = {"wells": WELLS, "maps": MAPS, "both": WELLS + MAPS}
KEY = ["mkey", "date", "target_date"]
OUT = WORK / "remote"


def archive_features(obs):
    """Fixed earlier era. Neither the target nor its well roster enters the predictors."""
    early = obs[obs.month < CUTOFF]
    m = nw.monthly(early)
    m["seasonMonth"] = m.month.str[5:]
    changes = site_changes(early)
    changes["seasonMonth"] = changes.date.str[5:]
    keys = ["boundary", "seasonMonth"]
    def robust(frame, field, columns):
        g = frame.groupby(keys)[field]
        count = g.size()
        return pd.DataFrame({columns[0]: g.median(), columns[1]: g.quantile(.75) - g.quantile(.25)})[count >= 3]
    return robust(m, "depth", WELLS[:2]).join(robust(changes, "move", WELLS[2:]), how="outer").reset_index()


def mask_vintage(frame):
    # Month-end information set, conditional on immediate access at portal publication.
    out = frame.copy()
    for fields, sources in [(WELLS, ["monthly.csv"]), (MAPS, ["cwc.zip", "canal.zip"])]:
        release = max(nw.SOURCES[k]["published"][:7] for k in sources)
        out.loc[out.date < release, fields] = np.nan
    return out


def assemble(folder):
    ids, names, areas = nw.geography()
    context = json.loads((nw.APP / "nwdp_context.json").read_bytes())
    obs, audit = nw.archive(nw.checked_file(folder, "monthly.csv", False), areas, names)
    if context["archive"] != audit or context["sources"] != nw.SOURCES:
        raise ValueError("NWDP snapshot mismatch")
    historic = archive_features(obs)
    rows = dataset().dropna(subset=["target"]).copy()
    if rows.date.min() < CUTOFF:
        raise ValueError("Archive overlaps state origins")
    links = []
    for i, r in enumerate(ids):
        if len(r["joinedSourceSeriesIds"]) == 1:
            info = context["mandals"][r["mandalId"]]
            links.append(dict(mkey=r["joinedSourceSeriesIds"][0], boundary=i,
                              commandPct=info["commandPct"], canalMapped=float(info["canals"])))
    rows["seasonMonth"] = rows.date.str[5:]
    rows = rows.merge(pd.DataFrame(links), on="mkey", how="left", validate="m:1")
    return rows.merge(historic, on=["boundary", "seasonMonth"], how="left", validate="m:1")


def fit(train, test, additions):
    """Match mandal_trial.predict. Reproduce and check its unmodified arm in every fold."""
    if train.empty or test.empty or train.target_date.max() > test.date.min():
        raise ValueError("Training labels exceed origin or empty fold")
    train, test = reset_mandal_base(train, test)
    for part in (train, test):
        part["hardRock"] = (part.aquifer_type == "hard_rock").astype(float)
        part["alluvial"] = (part.aquifer_type == "alluvial").astype(float)
    columns = list(tm.NUM) + ["hardRock", "alluvial"] + LOCAL + additions
    values = fit_change(train, test, columns)
    for band in DEPTHS:
        subset, use = train[train.depth == band], test.depth == band
        if len(subset) >= 500 and use.any():
            values[use] = .5 * (values[use] + fit_change(subset, test[use], columns))
    return values


def run_fold(train, test, reference, vintage=False):
    scores = test[KEY + ["target", "district", "depth", "season", "cur", "aquifer_type", "boundary"]].copy()
    scores["hasHistory"] = test.legacyMove.notna()
    scores["hasMap"] = test.commandPct.notna()
    scores["candidate"] = fit(train, test, [])
    old = reference.set_index(KEY).reindex(pd.MultiIndex.from_frame(test[KEY]))
    for field in ("target", "cur", "candidate"):
        if not np.allclose(old[field], scores[field], rtol=0, atol=1e-7):
            raise ValueError(f"Reference {field} does not reproduce")
    for name, cols in ARMS.items():
        scores[name] = fit(train, test, cols)
    if vintage:
        tr, te = mask_vintage(train), mask_vintage(test)
        for name, cols in [("wells", WELLS), ("maps", MAPS)]:
            scores[name + "Training"] = int(tr[cols].notna().any(axis=1).sum())
            scores[name + "Known"] = te[cols].notna().any(axis=1)
        available = [c for c in WELLS + MAPS if tr[c].notna().any()]
        scores["vintage"] = fit(tr, te, available) if available else scores.candidate
    scores["trainedThrough"] = train.target_date.max()
    return scores


def stats(d, col):
    delta = d[col] - d.target
    return dict(mae=round(float(delta.abs().mean()), 5), bias=round(float(delta.mean()), 5),
                over5=int((delta.abs() > 5).sum()), within1=int((delta.abs() <= 1).sum()))


def compare(d):
    if not len(d):
        return None
    return dict(n=len(d), sources=int(d.mkey.nunique()), months=int(d.target_date.nunique()),
                **{col: stats(d, col) for col in ["candidate", "cur", *ARMS, "vintage"] if col in d})


def report(scores, spatial=False):
    if scores.duplicated(KEY).any() or (scores.trainedThrough > scores.date).any():
        raise ValueError("Duplicate scores or future labels")
    report = dict(overall=compare(scores), history=compare(scores[scores.hasHistory]),
                  mapped=compare(scores[scores.hasMap]), deep=compare(scores[scores.depth == "20plus"]),
                  seasons={k: compare(x) for k, x in scores.groupby("season")},
                  terrain={k: compare(x) for k, x in scores.groupby("aquifer_type")})
    if spatial:
        report["folds"] = {int(k): compare(x) for k, x in scores.groupby("fold")}
    else:
        for name in ("wells", "maps"):
            known = scores[scores[name + "Known"]]
            supported = known[known[name + "Training"] > 0]
            report[name + "Vintage"] = dict(known=len(known), supported=len(supported),
                maxTraining=int(scores[name + "Training"].max()), results=compare(supported))
        report["deltaMaeVsCandidate"] = {}
        for col in [*ARMS, "vintage"]:
            pair = scores.assign(base=scores.candidate, candidate=scores[col])
            report["deltaMaeVsCandidate"][col] = [paired_blocks(pair, "base", n) for n in (3, 6, 12)]
    return report


def run(folder):
    OUT.mkdir(exist_ok=True, parents=True)
    rows = assemble(folder)
    ref = pd.read_csv(WORK / "rolling.csv")
    scored = []
    # Before 2024 only CGWB's May-August and August-November comparisons are needed.
    for cut in pd.period_range("2018-01", rows.target_date.max(), freq="3M"):
        early = str(cut) < tm.ROLL_START
        if early and cut.month not in (7, 10):
            continue
        quarter = rows[(rows.target_date >= str(cut)) & (rows.target_date < str(cut.asfreq("M","start") + 3))]
        test = quarter[quarter.target_date.str[5:].isin(["08", "11"])] if early else quarter
        if test.empty:
            continue
        train = tm.history_at_origin(rows, quarter)
        print("Origin block", cut, len(train), len(test), flush=True)
        scored.append(run_fold(train, test, ref, vintage=not early))
    temporal = pd.concat(scored, ignore_index=True)
    temporal.to_csv(OUT / "inputs.csv", index=False)
    test = rows[rows.target_date >= tm.ROLL_START]
    train = tm.history_at_origin(rows, test)
    geo = pd.read_csv(WORK / "spatial.csv")
    blocks = []
    for fold in range(4):
        outside = sorted(set(rows.district))[fold::4]
        sub, hold = train[~train.district.isin(outside)], test[test.district.isin(outside)]
        if set(sub.mkey) & set(hold.mkey):
            raise ValueError("District transfer overlap")
        print("District fold", fold, len(hold), flush=True)
        blocks.append(run_fold(sub, hold, geo).assign(fold=fold))
    spatial = pd.concat(blocks, ignore_index=True)
    spatial.to_csv(OUT / "spatial.csv", index=False)
    recent = temporal[temporal.target_date >= tm.ROLL_START]
    if set(map(tuple,recent[KEY].values)) != set(map(tuple,spatial[KEY].values)) or len(recent) != len(geo):
        raise ValueError("Paired test sample mismatch")
    result = dict(scope="Historical sensitivity only, no changes to either forecast", before=CUTOFF,
                  rolling=report(recent), unseenDistricts=report(spatial, True),
                  hashes={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in
                          [WORK/"rolling.csv", WORK/"spatial.csv", nw.APP/"nwdp_context.json", OUT/"inputs.csv"]})
    (ROOT/"reports/remote_inputs.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(result["rolling"]["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=nw.CACHE)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.folder)
