"""Research-only CGWB transfer. No write path into live forecasts or the parallel model."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import build_nwdp as nw
import mandal_network_trial as net
import validate_cross_network as cg
from remote_inputs import ARMS, OUT, ROOT

KEY = net.KEY
TRAIN_END = 2020
TEST_START = 2022
RADII = (0, 100, 250, 500, 1000)
MAIN_RADIUS = 250
MODELS = ["raw", "noChange", "half", "seasonalMedian", "scaled", "outsideDistrict"]


def xyz(points):
    a, b = np.deg2rad(points).T
    return np.column_stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)])


def measurements(path):
    # All known coordinates, even if the well was screened from the archive.
    archive = pd.read_csv(path, encoding="latin1", usecols=["Latitude", "Longitude"]).drop_duplicates().dropna()
    sensors = json.loads((ROOT / "phase3_levels/data/sensor_station_daily.json").read_bytes())["stations"]
    points = np.vstack([archive[["Latitude", "Longitude"]].to_numpy(), np.array([s[1:3] for s in sensors], float)])
    tree = cKDTree(xyz(points[np.isfinite(points).all(axis=1)]))
    metadata = pd.read_csv(cg.CGWB)[["station_code", "lat", "lon", "well_type"]].drop_duplicates()
    metadata = metadata[~metadata.station_code.duplicated(keep=False)].dropna().copy()
    dist, _ = tree.query(xyz(metadata[["lat", "lon"]].to_numpy()))
    metadata["distance"] = 2 * 6371008.8 * np.arcsin(dist / 2)
    _, shapes = cg.boundaries()
    return cg.cgwb_changes(shapes).merge(metadata, on="station_code", validate="m:1")


def by_mandal(wells, radius):
    part = wells[wells.distance > radius] if radius else wells
    # Co-located codes get one vote. Keep both the typical change and the change
    # in the median, which differ when the ordering of the wells changes.
    levels = ["start", "end", "change"]
    sites = part.groupby(KEY + ["lat", "lon"], as_index=False)[levels].median()
    return sites.groupby(KEY, as_index=False).agg(change=("change", "median"), sites=("change", "size"),
                                                 start=("start", "median"), end=("end", "median"))


def weight(x, y):
    """Least absolute error multiplier in [0,1]. Ties take the lower weighted median."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if not len(x) or not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError("Missing calibration observations")
    keep = x != 0
    if not keep.any():
        return 0.
    ratio, weights = y[keep] / x[keep], abs(x[keep])
    order = ratio.argsort()
    index = np.searchsorted(weights[order].cumsum(), weights.sum() / 2)
    return float(np.clip(ratio[order[index]], 0, 1))


def calibrate(train, test):
    if train.empty or test.empty or train.year.max() > TRAIN_END or test.year.min() < TEST_START:
        raise ValueError("Expected disjoint earlier calibration and later test")
    if train.target_date.max() >= test.date.min():
        raise ValueError("Late CGWB labels")
    out = test.copy()
    out["noChange"] = 0.
    out["half"] = .5 * out.raw
    params = {}
    for window, block in out.groupby("window"):
        earlier = train[train.window == window]
        w = weight(earlier.raw, earlier.change)
        typical = float(earlier.change.median())
        params[window] = dict(n=len(earlier), factor=w, medianM=typical)
        out.loc[block.index, "seasonalMedian"] = typical
        out.loc[block.index, "scaled"] = block.raw * w
        for district, local in block.groupby("district"):
            elsewhere = earlier[earlier.district != district]
            out.loc[local.index, "outsideDistrict"] = local.raw * weight(elsewhere.raw, elsewhere.change)
    if not np.isfinite(out[MODELS].to_numpy()).all():
        raise ValueError("Incomplete comparison")
    return out, params


def metrics(d, columns):
    if d.empty:
        return None
    clear = d.change.abs().round(6) >= .5
    falls = d.change.round(6) >= 2
    large = d.change.abs().round(6) >= 2
    scores = dict(n=len(d), mandals=int(d.boundary.nunique()), rounds=int(d.target_date.nunique()),
                  clear=int(clear.sum()), falls2=int(falls.sum()), large=int(large.sum()))
    for col in columns:
        err = d[col] - d.change
        band = d.start + d[col] - d.end
        alarm = d[col].round(6) >= 2
        scores[col] = dict(mae=round(float(err.abs().mean()), 4), bias=round(float(err.mean()), 4),
                           rmse=round(float(np.sqrt((err**2).mean())), 4),
                           within1=int((err.abs() <= 1).sum()), over5=int((err.abs() > 5).sum()),
                           conditionalDepthMAE=round(float(band.abs().mean()), 4),
                           directionPct=round(float((d.loc[clear, col] * d.change[clear] > 0).mean() * 100), 1)
                           if clear.any() and col != "noChange" else None,
                           largeMoveMAE=round(float(err[large].abs().mean()), 4) if large.any() else None,
                           fallHits=int((alarm & falls).sum()), falseAlarms=int((alarm & ~falls).sum()))
    return scores


def joined(base, wells, radius):
    d = base.drop(columns=["change", "wells"]).merge(by_mandal(wells, radius), on=KEY, validate="1:1")
    d["raw"] = d.candidate - d.cur
    return d


def evaluate(base, wells, radius):
    group = joined(base, wells, radius)
    train = group[group.year <= TRAIN_END]
    test, params = calibrate(train, group[group.year >= TEST_START])
    return test, dict(parameters=params, all=metrics(test, MODELS),
                      three=metrics(test[test.sites >= 3], MODELS))


def run(folder, include_inputs):
    path = nw.checked_file(folder, "monthly.csv", False)
    wells = measurements(path)
    base, _ = net.matched()
    if (base.lastTrainingTarget > base.date).any() or base.duplicated(KEY).any():
        raise ValueError("Invalid upstream backtest")
    report = {"scope": "Retrospective network transfer only. Earlier CGWB data used for calibration.",
              "lastCalibrationYear": TRAIN_END, "firstTestYear": TEST_START, "mainRadiusM": MAIN_RADIUS,
              "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                         [path, Path(cg.CGWB), ROOT / "phase3_levels/data/sensor_station_daily.json", net.WORK / "rolling.csv"]},
              "byRadius": {}}
    for radius in RADII:
        scores, review = evaluate(base, wells, radius)
        report["byRadius"][str(radius)] = review
        if radius == MAIN_RADIUS:
            OUT.mkdir(parents=True, exist_ok=True)
            scores.to_csv(OUT / "cgwb.csv", index=False)
            report["rounds"] = {k: metrics(d, MODELS) for k, d in scores.groupby("target_date")}
            report["depth"] = {str(k): metrics(d, MODELS) for k, d in scores.groupby(scores.cur >= 20)}
            report["wellType"] = {}
            for name, subset in wells.groupby("well_type"):
                part = joined(base, subset, radius)
                # Keep the all-well factors, no refitting to this type or period.
                part, _ = calibrate(joined(base[base.year <= TRAIN_END], wells, radius),
                                    part[part.year >= TEST_START])
                report["wellType"][name] = metrics(part, MODELS)
            print("Calibration", review["parameters"])
            print("Test", review["all"])
            print("3+ sites", review["three"])
    if include_inputs:
        file = OUT / "inputs.csv"
        expected = json.loads((ROOT / "reports/remote_inputs.json").read_bytes())["hashes"][file.name]
        if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise ValueError("Ablation outputs from different run")
        report["sha256"][file.name] = expected
        features = pd.read_csv(file)
        match = joined(base, wells, MAIN_RADIUS)
        match = match[match.year >= TEST_START]
        # Match only after predictions. No change labels from CGWB enter these fits.
        cols = ["mkey", "date", "target_date"]
        d = match.merge(features[cols + ["candidate", *ARMS]], on=cols, suffixes=("", "_ref"), validate="1:1")
        if len(d) != len(match) or not np.allclose(d.candidate, d.candidate_ref, atol=1e-7, rtol=0):
            raise ValueError("Inconsistent CGWB feature comparisons")
        for name in ARMS:
            d[name] -= d.cur
        report["featureTest"] = metrics(d, ["raw", *ARMS])
        print("Ablations", report["featureTest"])
    dest = ROOT / "reports/remote_cgwb.json" if include_inputs else OUT / "preliminary.json"
    dest.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=nw.CACHE)
    parser.add_argument("--without-inputs", action="store_true")
    args = parser.parse_args()
    run(args.folder, not args.without_inputs)
