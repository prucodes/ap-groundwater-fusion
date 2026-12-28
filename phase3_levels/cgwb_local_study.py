"""Post hoc, independent research estimator for measured CGWB sites only."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from remote_cgwb import MAIN_RADIUS, ROOT, KEY, OUT, TRAIN_END, TEST_START, measurements, metrics, nw, joined, net, by_mandal
from remote_inputs import fit, tm, dataset, stats

LOCAL = ["start", "monsoon", "dug", "bore", "lat", "lon", "historyChange", "startDeparture", "historicGap"]


def features(data):
    """Origin measurement required. Site normals frozen at the end of 2020."""
    data = data.sort_values(["station_code", "window", "year"]).copy()
    if data.duplicated(["station_code", "year", "window"]).any():
        raise ValueError("Duplicate station-window")
    group = [data.station_code, data.window]
    for field in ["start", "end", "change"]:
        past = data[field].where(data.year <= TRAIN_END)
        data["normal_" + field] = past.groupby(group).transform(lambda s: s.expanding(min_periods=2).median().shift())
    data["monsoon"] = (data.window == "may_aug").astype(float)
    data["dug"] = (data.well_type == "Dug Well").astype(float)
    data["bore"] = (data.well_type == "Bore Well").astype(float)
    data["startDeparture"] = data.start - data.normal_start
    data["historicGap"] = data.normal_end - data.start
    data["historyChange"] = data.normal_change
    return data


def prediction(train, test, columns=LOCAL, risk=False, first_test=TEST_START):
    if train.year.max() > TRAIN_END or test.year.min() < first_test or train.year.max() >= first_test:
        raise ValueError("Invalid chronological split")
    if risk:
        model = HistGradientBoostingClassifier(max_iter=60, max_leaf_nodes=8, min_samples_leaf=40,
                                              learning_rate=.07, early_stopping=False,
                                              l2_regularization=2, random_state=41)
        model.fit(train[columns], train.change.round(6) >= 2)
        return model.predict_proba(test[columns])[:, 1]
    model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=60, max_leaf_nodes=8,
                                          min_samples_leaf=40, learning_rate=.07,
                                          early_stopping=False, l2_regularization=2, random_state=41)
    model.fit(train[columns], train.change)
    # Avoid predicting a negative depth below ground in this screened sample.
    return np.maximum(-test.start.to_numpy(), model.predict(test[columns]))


def queue(frame, methods):
    """Same review capacity per round. Station scores aggregated as ranks, not probabilities."""
    result = {}
    for col in methods:
        ordered = frame.sort_values([col, "boundary"], ascending=[False, True])
        rank = ordered.groupby("target_date").cumcount()
        size = ordered.groupby("target_date").boundary.transform("size")
        top = rank < np.ceil(size / 10)
        event = ordered.change.round(6) >= 2
        hits = int((top & event).sum())
        result[col] = dict(review=int(top.sum()), hits=hits, missed=int(event.sum()) - hits,
                           falseAlarms=int(top.sum()) - hits)
    return result


def without_current_cgwb(points, original):
    """Does historical local network change help on its own? No origin CGWB reading required."""
    base, _ = net.matched()
    rows = joined(base, points, MAIN_RADIUS)
    history = by_mandal(points, MAIN_RADIUS)
    # These normals require at least two *earlier* rounds, frozen during evaluation.
    values = []
    for year in sorted(rows.year.unique()):
        past = history[history.year < min(year, TRAIN_END + 1)]
        normals = past.groupby(["boundary", "window"]).change.agg(["size", "median"])
        normals = normals[normals["size"] >= 2]["median"].rename("earlierChange")
        values.append(rows[rows.year == year].join(normals, on=["boundary", "window"]))
    rows = pd.concat(values)
    rows["seasonalChange"] = rows.seasonal_base - rows.cur
    test = original.merge(rows[KEY+["earlierChange", "seasonalChange"]], on=KEY, validate="1:1")
    if len(test) != len(original):
        raise ValueError("Missing transfer rows")
    test["earlierOnly"] = test.earlierChange.fillna(test.seasonalMedian)
    for season, block in test.groupby("window"):
        train = rows[(rows.window == season) & (rows.year <= TRAIN_END)]
        if train.target_date.max() >= block.date.min():
            raise ValueError("Future CGWB measurements")
        cols = ["raw", "cur", "seasonalChange"]
        for name, fields in [("stateOnly", cols), ("withEarlier", cols + ["earlierChange"])]:
            model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=40, max_leaf_nodes=5,
                                                  min_samples_leaf=40, learning_rate=.07, random_state=41,
                                                  early_stopping=False, l2_regularization=2)
            model.fit(train[fields], train.change)
            test.loc[block.index, name] = model.predict(block[fields])
        districts = sorted(set(block.district) | set(train.district))
        for fold in range(4):
            held = districts[fold::4]
            tr, te = train[~train.district.isin(held)], block[block.district.isin(held)]
            if te.empty:
                continue
            if set(tr.boundary) & set(te.boundary):
                raise ValueError("Boundary crossed transfer folds")
            model.fit(tr[cols + ["earlierChange"]], tr.change)
            test.loc[te.index, "districtEarlier"] = model.predict(te[cols + ["earlierChange"]])
    models = ["noChange", "raw", "scaled", "stateOnly", "earlierOnly", "withEarlier", "districtEarlier"]
    if test[models].isna().any().any():
        raise ValueError("Missing transfer estimates")
    test.to_csv(OUT/"cgwb_transfer.csv",index=False)
    return dict(overall=metrics(test, models),
                trainingRounds={k:len(v) for k,v in rows[(rows.year <= TRAIN_END) & rows.window.isin(test.window)].groupby("target_date")},
                three=metrics(test[test.sites >= 3],models), topTenth=queue(test,["raw","withEarlier","districtEarlier"]),
                historyAvailable=metrics(test.dropna(subset=["earlierChange"]), models),
                rounds={k:metrics(x, models) for k,x in test.groupby("target_date")})


def replay_earlier(points):
    """Earlier sensitivity only. The main local model uses these observations when training."""
    results = {}
    for year in range(2017, TRAIN_END + 1):
        train = points[points.year < year]
        test = points[points.year == year].copy()
        if test.empty:
            continue
        test["localTree"] = prediction(train, test, first_test=year)
        test["noChange"] = 0.
        test["target_date"] = test.year.astype(str) + test.window.map({"may_aug": "-08", "aug_nov": "-11"})
        cols = ["change", "start", "end", "localTree", "noChange"]
        keys = KEY + ["target_date"]
        sites = test.groupby(keys+["lat", "lon"], as_index=False)[cols].median()
        areas = sites.groupby(keys,as_index=False)[cols].median()
        for k, x in areas.groupby("target_date"):
            # Median change is the estimand here. Drop depth errors for this check.
            data = metrics(x, ["localTree", "noChange"])
            for model in ("localTree", "noChange"):
                data[model].pop("conditionalDepthMAE")
            results[k] = data
    return results


def local_model(folder):
    points = measurements(nw.checked_file(folder, "monthly.csv", False))
    points = points[points.distance > MAIN_RADIUS].copy()
    ids, _, _ = nw.geography()
    points["areaDistrict"] = points.boundary.map({i: r["districtName"] for i, r in enumerate(ids)})
    points = features(points)
    train = points[points.year <= TRAIN_END]
    test = points[points.year >= TEST_START].copy()
    test["localTree"] = prediction(train, test)
    test["noHistory"] = prediction(train, test, LOCAL[:6])
    test["risk"] = prediction(train, test, risk=True)
    test["noChange"] = 0.
    test["seasonalMedian"] = test.window.map(train.groupby("window").change.median())
    test["ownHistory"] = test.historyChange.fillna(test.seasonalMedian)
    districts = sorted(points.areaDistrict.unique())
    for i in range(4):
        held = districts[i::4]
        tr = train[~train.areaDistrict.isin(held)]
        te = test[test.areaDistrict.isin(held)]
        if set(tr.station_code) & set(te.station_code):
            raise ValueError("Station in held district")
        # Local past readings are available, but the fitted response function
        # has not been trained on these districts.
        test.loc[te.index, "districtTree"] = prediction(tr, te)
        test.loc[te.index, "districtRisk"] = prediction(tr, te, risk=True)
    ranks = ["risk", "districtRisk"]
    methods = ["noHistory", "noChange", "seasonalMedian", "ownHistory", "localTree", "districtTree"]
    if test[methods + ranks].isna().any().any():
        raise ValueError("Incomplete station predictions")
    test["target_date"] = test.year.astype(str) + test.window.map({"may_aug": "-08", "aug_nov": "-11"})
    labels = ["start", "end", "change"]
    # Aggregate predicted future levels separately from the median of changes.
    depths = []
    for name in methods:
        depths.append(name + "End")
        test[name + "End"] = test.start + test[name]
    keys = KEY + ["target_date"]
    cols = labels + methods + depths + ranks
    site = test.groupby(keys + ["lat", "lon"], as_index=False)[cols].median()
    area = site.groupby(keys, as_index=False)[cols].median()
    area["sites"] = site.groupby(keys).size().to_numpy()

    def score(frame):
        stats = metrics(frame, methods)
        if stats:
            for method in methods:
                stats[method]["conditionalDepthMAE"] = round(float((frame[method+"End"] - frame.end).abs().mean()), 4)
        return stats
    original = pd.read_csv(OUT/"cgwb.csv")
    matched = area.merge(original[KEY+["change", "raw", "scaled"]], on=KEY, validate="1:1", suffixes=("", "_ref"))
    if len(matched) != len(original) or not np.allclose(matched.change, matched.change_ref):
        raise ValueError("Different external comparison sample")
    matched.to_csv(OUT/"cgwb_local.csv", index=False)
    result = dict(scope="Exploratory site model. Needs a current CGWB measurement in each well.",
                  calibration=dict(pairs=len(train), stations=int(train.station_code.nunique()),
                                   lastYear=int(train.year.max())), stations=int(test.station_code.nunique()),
                  earlierReplay=replay_earlier(points),
                  withoutCurrentReading=without_current_cgwb(points, original),
                  unseenStations=score(test[~test.station_code.isin(train.station_code)]),
                  topTenth=dict(sameCases=queue(matched, ranks + ["localTree", "raw"]),
                                all=queue(area, ranks + ["localTree"]),
                                rounds={k:queue(x,ranks + ["localTree"]) for k,x in area.groupby("target_date")}),
                  sameCases=score(matched), sameThree=score(matched[matched.sites >= 3]), all=score(area),
                  allThree=score(area[area.sites >= 3]),
                  rounds={k:score(x) for k,x in area.groupby("target_date")},
                  byWellTypeAtStation={k:score(x) for k,x in test.groupby("well_type")})
    print("CGWB", {k:result[k]["localTree"] for k in ["sameCases", "all"]}, flush=True)
    return result


def placebo():
    # A release date can encode a time trend irrespective of local geography.
    saved = pd.read_csv(OUT/"inputs.csv")
    saved = saved[saved.mapsTraining > 0].copy()
    raw = dataset().dropna(subset=["target"])
    keys = ["mkey", "date", "target_date"]
    # Derive the mask from all mapped series, including those without recent targets.
    records = json.loads((nw.APP/"mandal_groundwater_records_v2.json").read_bytes())["records"]
    known = {r["identity"]["joinedSourceSeriesIds"][0] for r in records if len(r["identity"]["joinedSourceSeriesIds"]) == 1}
    release = max(nw.SOURCES[k]["published"][:7] for k in ("canal.zip", "cwc.zip"))
    raw["covered"] = (raw.mkey.isin(known) & (raw.date >= release)).astype(float)
    fits = []
    for _, group in saved.groupby("trainedThrough"):
        te = raw[raw.target_date.isin(group.target_date.unique())]
        tr = tm.history_at_origin(raw, te)
        if int(tr.covered.sum()) != group.mapsTraining.iloc[0]:
            raise ValueError("Different release masks")
        pred = te[keys].copy()
        pred["maskOnly"] = fit(tr, te, ["covered"])
        fits.append(pred)
    df = saved.merge(pd.concat(fits), on=keys, validate="1:1")
    if len(df) != len(saved):
        raise ValueError("Missing cases")
    return {name: dict(n=len(part), **{col:stats(part,col) for col in ["candidate","vintage","maskOnly","cur"]})
            for name,part in [("supported",df[df.hasMap]), *df[df.hasMap].groupby("target_date")]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=nw.CACHE)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        result = local_model(args.folder)
        result["mapControl"] = placebo()
    (ROOT/"reports/cgwb_local_study.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
