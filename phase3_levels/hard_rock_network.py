"""Independent calendars and separate labels. No target water levels in predictors."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import cgwb_local_study as local
import cgwb_seasonal as seasonal
import remote_cgwb as rc
from build_levels_engine import aquifer_of
from hard_rock_trial import KEY, OUT, ROOT, counts, selected

SITE = local.LOCAL + ["rockFlag", "alluvial", "swing", "priorRate", "previousChange", "yearsSince"]
GROUP = ["boundary", "year", "window", "target_date"]


def site_history(points):
    x = local.features(points)
    x["rockFlag"] = (x.aquifer == "hard_rock").astype(float)
    x["alluvial"] = (x.aquifer == "alluvial").astype(float)
    # Freeze all additional climate normals and last observations before the test period.
    keys = [x.station_code, x.window]
    earlier = x.change.where(x.year <= 2020)

    def lag(values):
        return values.groupby(keys).shift().groupby(keys).ffill()

    x["previousChange"] = lag(earlier)
    x["yearsSince"] = x.year - lag(x.year.where(earlier.notna()))
    x["swing"] = earlier.groupby(keys).transform(lambda s: s.expanding(min_periods=2).std().shift())
    event = (earlier.round(6) >= 2).astype(float).where(earlier.notna())
    x["priorRate"] = event.groupby(keys).transform(lambda s: s.expanding(min_periods=2).mean().shift())
    return x


def station_fit(points, first):
    d = site_history(points)
    tr, te = d[d.year <= 2020], d[d.year >= first].copy()
    te["noChange"] = 0.0
    te["normal"] = te.historyChange.fillna(te.window.map(tr.groupby("window").change.median()))
    te["originalLocal"] = local.prediction(tr, te)
    te["augmented"] = local.prediction(tr, te, SITE)
    te["siteRisk"] = local.prediction(tr, te, SITE, risk=True)
    te["rockFlag"] = te.rockFlag.astype(float)
    te["boreRock"] = te.bore * te.rockFlag
    for i in range(4):
        districts = sorted(set(d.district))[i::4]
        other, held = tr[~tr.district.isin(districts)], te[te.district.isin(districts)]
        if set(other.station_code) & set(held.station_code):
            raise ValueError("Cross-district reuse")
        if not held.empty:
            te.loc[held.index, "districtRisk"] = local.prediction(other, held, SITE, risk=True)
            te.loc[held.index, "districtPoint"] = local.prediction(other, held, SITE)
    te["target_date"] = te.year.astype(str) + te.window.map(
        {"may_aug": "-08", "aug_nov": "-11", "jan_may": "-05"}
    )
    columns = [
        "start",
        "end",
        "change",
        "normal",
        "noChange",
        "augmented",
        "originalLocal",
        "siteRisk",
        "districtRisk",
        "districtPoint",
        "rockFlag",
        "boreRock",
        "bore",
    ]
    if te[columns].isna().any().any():
        raise ValueError("Incomplete predictions")
    site = te.groupby(GROUP + ["lat", "lon"], as_index=False)[columns].median()
    area = site.groupby(GROUP, as_index=False)[columns].median()
    area["locations"] = site.groupby(GROUP).size().to_numpy()
    area["mkey"] = area.boundary.astype(str)
    return area, dict(trainingPairs=len(tr), testPairs=len(te), trainingThrough=int(tr.year.max()))


def summary(d, arms, ranks):
    if d.empty:
        return None
    event = d.change.round(6) >= 2
    result = rc.metrics(d, arms)
    for arm in arms:
        result[arm].pop("conditionalDepthMAE")
    for pct in [10, 20]:
        result[str(pct)] = {k: counts(selected(d, k, pct / 100), event) for k in ranks}
    return result


def derive_external(monthly):
    path = rc.nw.checked_file(monthly, "monthly.csv", False)
    points = rc.measurements(path)
    points = points[points.distance > 250].copy()
    ids, _, _ = rc.nw.geography()
    points["district"] = points.boundary.map({i: r["districtName"] for i, r in enumerate(ids)})
    points["aquifer"] = points.district.map(lambda x: aquifer_of(x)[0])
    calls, details = station_fit(points, 2022)
    base = pd.read_csv(rc.OUT / "cgwb.csv")
    check = pd.read_csv(rc.OUT / "cgwb_local.csv")
    dataset = base.merge(
        calls.drop(columns=["mkey", "noChange", "start", "end"]),
        on=GROUP,
        validate="1:1",
        suffixes=("", "_test"),
    )
    dataset = dataset.merge(check[GROUP + ["localTree"]], on=GROUP, validate="1:1")
    if (
        len(dataset) != len(base)
        or not np.allclose(dataset.change, dataset.change_test)
        or not np.allclose(dataset.originalLocal, dataset.localTree)
        or not (dataset.sites == dataset.locations).all()
    ):
        raise ValueError("External case mismatch")
    rock = pd.read_csv(OUT / "rolling.csv")
    pooled = pd.read_csv(OUT / "pooled.csv")
    dataset = dataset.merge(pooled[KEY + ["eventScore", "fallRateRank"]], on=KEY, validate="1:1")
    dataset = dataset.merge(
        rock[KEY + ["rockMove", "eventScore", "candidateMove"]],
        on=KEY,
        how="left",
        validate="1:1",
        suffixes=("", "Rock"),
    )
    hard = dataset.aquifer_type == "hard_rock"
    if (
        len(dataset) != len(base)
        or not (dataset.rockMove.notna() == hard).all()
        or not np.allclose(dataset.loc[hard, "candidateMove"], dataset.loc[hard, "raw"])
    ):
        raise ValueError("Mismatched state backtest")
    dataset["hybridMove"] = dataset.rockMove.fillna(dataset.raw)
    dataset["hybridRisk"] = dataset.eventScoreRock.fillna(dataset.eventScore)
    dataset["midpointMove"] = (dataset.hybridMove + dataset.raw) / 2
    dataset["siteAndState"] = (dataset.siteRisk + dataset.hybridRisk) / 2
    # Compare against hard-rock selection at random within the group, not an outcome tie-break.
    arms = ["noChange", "raw", "hybridMove", "midpointMove", "originalLocal", "augmented", "districtPoint"]
    ranks = [
        "raw",
        "hybridMove",
        "eventScore",
        "hybridRisk",
        "fallRateRank",
        "siteRisk",
        "districtRisk",
        "siteAndState",
    ]
    details["rockExpectedAt10"] = round(
        sum(
            min(1.0, np.ceil(len(g) * 0.1) / g.rockFlag.sum())
            * ((g.rockFlag == 1) & (g.change.round(6) >= 2)).sum()
            for _, g in dataset.groupby("year")
        ),
        2,
    )
    for c in ranks:
        dataset[c + "_review"] = selected(dataset, c, 0.10)
    dataset.to_csv(OUT / "declines.csv", index=False)

    def score(x):
        return summary(x, arms, ranks)

    # Earlier matched rounds use no CGWB response fitting or test-informed station predictors.
    original, _ = rc.net.matched()
    old = rc.joined(original, points, 250)
    old = old[old.year <= 2020].merge(pooled[KEY + ["eventScore", "fallRateRank"]], on=KEY, validate="1:1")
    old["noChange"] = 0.0
    return dict(
        **details,
        all=score(dataset),
        hard=score(dataset[hard]),
        borePresence=score(dataset[dataset.bore > 0]),
        three=score(dataset[dataset.locations >= 3]),
        year={str(k): score(v) for k, v in dataset.groupby("year")},
        earlier={
            k: summary(v, ["raw", "noChange"], ["raw", "eventScore", "fallRateRank"])
            for k, v in old.groupby("window")
        },
    )


def four_month():
    clean = pd.read_csv(OUT / "seasonal.csv", parse_dates=["date"])
    labels = seasonal.pairs(clean[clean.metres > 250])
    labels = labels[labels.year >= 2000].copy()
    calls, details = station_fit(labels, 2024)
    if not set(calls.year).issubset({2024, 2025}):
        raise ValueError("Unexpected assessment years")
    calls.to_csv(OUT / "january_may.csv", index=False)

    def evaluate(d):
        return summary(
            d,
            ["noChange", "normal", "originalLocal", "augmented", "districtPoint"],
            ["normal", "originalLocal", "augmented", "siteRisk", "districtRisk"],
        )

    return dict(
        **details,
        all=evaluate(calls),
        hard=evaluate(calls[calls.rockFlag == 1]),
        three=evaluate(calls[calls.locations >= 3]),
        year={str(k): evaluate(v) for k, v in calls.groupby("year")},
    )


def run(folder):
    files = [
        OUT / "rolling.csv",
        OUT / "pooled.csv",
        OUT / "seasonal.csv",
        rc.OUT / "cgwb.csv",
        rc.OUT / "cgwb_local.csv",
    ]
    summary = {
        "scope": "Separate retrospective benchmarks only, scores are for review ranking, not alerts.",
        "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    }
    with threadpool_limits(limits=1):
        summary["original"] = derive_external(folder)
        print("Original", summary["original"]["all"]["10"], flush=True)
        summary["janMay"] = four_month()
    (ROOT / "reports/hard_rock_network.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--monthly", type=Path, default=rc.nw.CACHE)
    run(parser.parse_args().monthly)
