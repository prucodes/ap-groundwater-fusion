"""Compare earlier three-month hindcasts against changes at fixed NWDP sites.

The two state products may share wells. This is a consistency check only.
CWC geometry is used to group errors after prediction, never to fit the model.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from build_nwdp import APP, ROOT, CACHE, SOURCES, archive, checked_file, geography
from series_quality import history_carried_forward

PAIRS = ROOT / "data/raw/experiments/mandal_trial/blends.csv"
KEY = ["boundary", "date", "target_date"]


def site_changes(obs):
    # Match identifiers first. Otherwise replacing a deep well with a shallow
    # one would look like a rise even if neither well moved.
    start = obs.rename(columns={"month": "date", "depth": "initial"})
    start["target_date"] = (pd.PeriodIndex(start.date, freq="M") + 3).astype(str)
    both = start.merge(obs.rename(columns={"month": "target_date"}),
                       on=["id", "site", "boundary", "target_date"], validate="1:1")
    both["move"] = both.depth - both.initial
    sites = both.groupby(KEY + ["site"], as_index=False).move.median()
    return sites.groupby(KEY, as_index=False).agg(move=("move", "median"), sites=("site", "size"))


def align(frame, ids, summary):
    if (frame.lastTrainingTarget.isna().any() or (frame.lastTrainingTarget > frame.date).any()
            or frame.duplicated(["mkey", "target_date"]).any()
            or not ((pd.PeriodIndex(frame.date, freq="M") + 3).astype(str) == frame.target_date).all()):
        raise ValueError("Invalid hindcast dates or repeated forecast")
    sources = pd.DataFrame([dict(mkey=r["joinedSourceSeriesIds"][0], boundary=i,
                                 command=summary[r["mandalId"]]["commandPct"] > 0)
                            for i, r in enumerate(ids) if len(r["joinedSourceSeriesIds"]) == 1])
    sources = sources[~sources.mkey.duplicated(False)]
    blocked = history_carried_forward()
    keep = ~(frame.date.isin(blocked) | frame.target_date.isin(blocked))
    return frame[keep].merge(sources, on="mkey", validate="m:1")


def score(part):
    if part.empty:
        return None
    clear = part.move.abs().round(6) >= .5
    result = dict(pairs=len(part), mandals=int(part.boundary.nunique()), months=int(part.target_date.nunique()),
                  first=part.target_date.min(), last=part.target_date.max(), clear=int(clear.sum()))
    for field in ["candidate", "direct", "blend", "cur"]:
        diff = part[field] - part.cur
        error = diff - part.move
        result[field] = dict(maeM=round(float(error.abs().mean()), 4), biasM=round(float(error.mean()), 4),
                             directionPct=round(float(100 * (diff[clear] * part.move[clear] > 0).mean()), 1)
                             if clear.any() and field != "cur" else None)
    return result


def run(folder):
    ids, names, areas = geography()
    context = json.loads((APP / "nwdp_context.json").read_bytes())
    obs, audit = archive(checked_file(folder, "monthly.csv", False), areas, names)
    if audit != context["archive"] or SOURCES != context["sources"]:
        raise ValueError("Build the same NWDP edition before scoring")
    raw = pd.read_csv(PAIRS)
    # Reconcile this replay with the previously published research experiment.
    trial = json.loads((ROOT / "reports/mandal_trial.json").read_bytes())
    if len(raw) != trial["rolling"]["candidate"]["n"] or any(
        round(float((raw[m] - raw.target).abs().mean()), 4) != trial["rolling"][m]["mae"]
        for m in ["candidate", "cur", "direct"]
    ):
        raise ValueError("Research sample changed")
    matched = align(raw, ids, context["mandals"]).merge(site_changes(obs), on=KEY, validate="1:1")
    robust = matched[matched.sites >= 3]
    if robust.empty:
        raise ValueError("No repeated sites")
    report = dict(scope="Retrospective 3-month change, possibly shared state wells. No field certification.",
                  model=trial["version"], inputSha256=hashlib.sha256(PAIRS.read_bytes()).hexdigest(),
                  archiveSha256=SOURCES["monthly.csv"]["sha256"], all=score(matched),
                  threeLocations=score(robust), deep=score(robust[robust.cur >= 20]),
                  byCommandOverlap={str(k): score(part) for k, part in robust.groupby("command")},
                  bySeason={k: score(part) for k, part in robust.groupby("season")})
    (APP / "nwdp_check.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(report["threeLocations"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=CACHE)
    run(parser.parse_args().folder)
