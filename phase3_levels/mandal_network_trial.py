"""External measurement check of historical changes. Never fit on CGWB labels."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import validate_cross_network as network
from build_levels_engine import resolve_locations, sha256
from mandal_trial import BASE, ROOT, WORK
from series_quality import history_carried_forward

KEY = ["boundary", "year", "window"]


def matched():
    geo, shapes = network.boundaries()
    wells = network.cgwb_changes(shapes)
    # Exclude station codes whose coordinates change between visits.
    raw = pd.read_csv(network.CGWB)
    stable = raw[["station_code", "lat", "lon"]].drop_duplicates().groupby("station_code").size()
    wells = wells[wells.station_code.isin(stable.index[stable == 1])]
    medians = wells.groupby(KEY, as_index=False).agg(change=("change", "median"), wells=("station_code", "nunique"))
    history = pd.read_csv(BASE / "apwrims/apwrims_gw_history.csv")
    history = history[history.level_mbgl.between(0, network.MAX_DEPTH, inclusive="neither")].copy()
    history["mkey"] = history.mandal_uuid
    _, basis, boundaries = resolve_locations(history, geo)
    own = {k: v for k, v in boundaries.items() if v is not None and basis[k] in ("boundary_exact", "boundary_alias")}
    counts = pd.Series(list(own.values())).value_counts()
    single = {k: v for k, v in own.items() if counts[v] == 1}
    trial = pd.read_csv(WORK / "rolling.csv")
    if (trial.lastTrainingTarget > trial.date).any():
        raise ValueError("Future training outcome")
    reference = pd.read_csv(network.ROWS)[["mkey", "origin", "target_date", "blend", "noChange", "actual"]]
    trial = trial.merge(reference.rename(columns={"origin": "date"}), on=["mkey", "date", "target_date"],
                        how="inner", validate="1:1")
    if not (np.allclose(trial.cur, trial.noChange) and np.allclose(trial.target, trial.actual)):
        raise ValueError("Forecast inputs or outcomes differ")
    trial["boundary"] = trial.mkey.map(single)
    trial = trial.dropna(subset=["boundary"]).copy()
    trial["year"] = trial.date.str[:4].astype(int)
    frozen = set(history_carried_forward())
    parts = []
    for key, (start, end, _) in network.WINDOWS.items():
        years = {year for year in wells.year.unique()
                 if not any(f"{year}-{m:02d}" in frozen for m in range(start, end + 1))}
        parts.append(trial[(trial.date.str[5:].astype(int) == start) & trial.year.isin(years) &
                           (trial.target_date.str[5:].astype(int) == end)].assign(window=key))
    cases = pd.concat(parts).merge(medians, on=KEY, validate="1:1")
    used = wells.merge(cases[KEY], on=KEY, validate="m:1")
    return cases, int(used.station_code.nunique())


def score(cases):
    clear = cases.change.abs().round(6) >= network.MIN_MOVE
    result = {"pairs": len(cases), "mandals": int(cases.boundary.nunique()), "clear": int(clear.sum())}
    for col in ["candidate", "local", "blend", "target", "seasonal_base", "cur"]:
        delta = cases[col] - cases.cur
        result[col] = {"maeChangeM": round(float((delta - cases.change).abs().mean()), 4),
                       "directionPct": round(float(100 * (np.sign(delta[clear]) ==
                                        np.sign(cases.change[clear])).mean()), 2) if clear.any() and col != "cur" else None}
    return result


if __name__ == "__main__":
    cases, stations = matched()
    if cases.empty:
        raise ValueError("No external comparison")
    result = {"scope": "Exploratory change check on CGWB, using matched state series only",
              "stations": stations, "clearThresholdM": network.MIN_MOVE, "manualSha256": sha256(Path(network.CGWB)),
              "overall": score(cases), "years": {str(k): score(g) for k, g in cases.groupby("year")},
              "windows": {k: score(g) for k, g in cases.groupby("window")}}
    for key, part in {"atLeastThreeWells": cases[cases.wells >= 3],
                      "oppositeToPriorYear": cases[(cases.seasonal_base - cases.cur) * cases.change < 0]}.items():
        if len(part):
            result[key] = score(part)
    (ROOT / "reports/mandal_network_trial.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(stations, result["overall"])
