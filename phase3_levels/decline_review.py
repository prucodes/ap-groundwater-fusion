"""Post hoc decline review. Predictors stop at the stated observation month."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
import shapely

from hard_rock_trial import OUT, ROOT, counts, selected
import remote_cgwb as rc
from series_quality import history_carried_forward


def may_panel(monthly):
    wells = pd.read_csv(rc.cg.CGWB)
    wells = wells[(wells.date.str[5:7] == "05") & wells.level_mbgl.between(0, 60, inclusive="neither")].copy()
    wells["year"] = wells.date.str[:4].astype(int)
    _, shapes = rc.cg.boundaries()
    tree = shapely.STRtree(shapes)
    # No future test of whether a station came back or changed wells.
    i, b = tree.query(shapely.points(wells.lon, wells.lat), predicate="within")
    panel = wells.iloc[i].assign(boundary=b)
    panel = panel[~panel.index.duplicated(False)]
    state = (
        pd.read_csv(monthly, encoding="latin1", usecols=["Latitude", "Longitude"]).dropna().drop_duplicates()
    )
    sensors = json.loads((ROOT / "phase3_levels/data/sensor_station_daily.json").read_bytes())["stations"]
    tree = cKDTree(
        rc.xyz(np.vstack([state[["Latitude", "Longitude"]].to_numpy(), [s[1:3] for s in sensors]]))
    )
    dist, _ = tree.query(rc.xyz(panel[["lat", "lon"]].to_numpy()))
    panel = panel[2 * 6371008.8 * np.arcsin(dist / 2) > 250].copy()
    panel["mayBore"] = panel.well_type == "Bore Well"
    return panel.groupby(["boundary", "year"], as_index=False).agg(
        mayBore=("mayBore", "any"), mayStations=("station_code", "nunique")
    )


def add_evidence(cases, panel, history):
    d = cases.merge(panel, on=["boundary", "year"], how="left", validate="1:1")
    if d.mayBore.isna().any() or not d.window.eq("may_aug").all():
        raise ValueError("Missing May panel")
    d["boreFirst"] = d.raw + 150 * d.mayBore.astype(int)
    hist = history[
        history.level_mbgl.between(0, 60, inclusive="neither") & ~history.date.isin(history_carried_forward())
    ]
    lookup = hist.set_index(["mandal_uuid", "date"]).level_mbgl
    for suffix, name in [("-06", "june"), ("-07", "july")]:
        keys = pd.MultiIndex.from_arrays([d.mkey, d.year.astype(str) + suffix])
        change = lookup.reindex(keys).to_numpy() - d.cur
        d[name + "Known"] = np.isfinite(change)
        d[name] = np.where(np.isfinite(change), change, d.raw)
        d[name + "Bore"] = d[name] + 150 * d.mayBore.astype(int)
    return d


def assess(d):
    if d.empty:
        return None
    event = d.change.round(6) >= 2
    result = dict(
        n=len(d),
        events=int(event.sum()),
        mayBore=int(d.mayBore.sum()),
        boreEvents=int((event & d.mayBore).sum()),
        juneKnown=int(d.juneKnown.sum()),
        julyKnown=int(d.julyKnown.sum()),
    )
    for pct in [10, 20]:
        result[str(pct)] = {
            k: counts(selected(d, k, pct / 100), event)
            for k in ["raw", "boreFirst", "june", "juneBore", "july", "julyBore"]
        }
    return result


def run(folder):
    path = rc.nw.checked_file(folder, "monthly.csv", False)
    panel = may_panel(path)
    history = pd.read_csv(ROOT / "phase3_levels/apwrims/apwrims_gw_history.csv")
    current = add_evidence(pd.read_csv(OUT / "declines.csv"), panel, history)
    old, _ = rc.net.matched()
    past = rc.joined(old[(old.year <= 2020) & (old.window == "may_aug")], rc.measurements(path), 250)
    early = add_evidence(past, panel, history)
    for col in ["raw", "boreFirst", "june", "juneBore", "july", "julyBore"]:
        for pct in [10, 20]:
            current[col + str(pct)] = selected(current, col, pct / 100)
    current.to_csv(OUT / "follow_up.csv", index=False)
    if len(current) != 427 or int((current.change.round(6) >= 2).sum()) != 31:
        raise ValueError("Expected the original 427-case review panel")
    result = dict(
        scope="Post hoc, origin roster and matched outcomes. June and July require later observations.",
        sameCases=assess(current),
        earlier=assess(early),
        years={str(k): assess(v) for k, v in pd.concat([early, current]).groupby("year")},
    )
    (ROOT / "reports/decline_review.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    for k, v in result["years"].items():
        print(k, v["n"], v["events"], v["boreEvents"], {key: z["hits"] for key, z in v["10"].items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--monthly", type=Path, default=rc.nw.CACHE)
    run(parser.parse_args().monthly)
