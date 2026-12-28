"""Research checks use synthetic rows or immutable reports. No network calls or raw cache."""
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase3_levels"))
import cgwb_local_study as study
import remote_cgwb as cg
import remote_inputs as inputs


def report(name):
    return json.loads((ROOT/"reports"/(name+".json")).read_bytes())


def test_publication_masks_keep_unknown_and_zero_separate():
    cols = inputs.WELLS + inputs.MAPS
    rows = pd.DataFrame(dict(date=["2025-10", "2025-11", "2026-07", "2026-08"],
                             **{k:[0., 0., 0., 0.] for k in cols}))
    out = inputs.mask_vintage(rows)
    assert out.loc[0, cols].isna().all()
    assert out.loc[1:2, inputs.WELLS].isna().all().all()
    assert (out.loc[1:2, inputs.MAPS] == 0).all().all()
    assert (out.loc[3, cols] == 0).all()
    assert (rows[cols] == 0).all().all()


def test_transfer_checks_location_weight_and_time():
    assert cg.weight([1, -5, 1], [1, -2, 0]) == pytest.approx(.4)
    assert cg.weight([1, 1], [3, 4]) == 1
    assert cg.weight([0], [4]) == 0
    assert cg.weight([1], [-2]) == 0
    with pytest.raises(ValueError):
        cg.weight([1], [np.nan])
    with pytest.raises(ValueError):
        cg.calibrate(pd.DataFrame({"year":[2022]}), pd.DataFrame({"year":[2022]}))
    with pytest.raises(ValueError):
        cg.calibrate(pd.DataFrame({"year":[2020], "target_date":["2022-05"]}),
                     pd.DataFrame({"year":[2022], "date":["2022-05"]}))
    rows = pd.DataFrame(dict(boundary=1, year=2022, window="may_aug", start=2., lat=16.,
                             end=[2., 2., 10., 6.], lon=[79., 79., 80., 81.],
                             change=[0., 0., 8., 4.], distance=[260, 260, 500, 250]))
    reduced = cg.by_mandal(rows, 250)
    assert reduced.sites.tolist() == [2] and reduced.change.tolist() == [4.]


def test_station_history_excludes_current_and_future_observations():
    frame = pd.DataFrame(dict(year=[2013,2019,2020,2021,2022,2023], station_code=1, window="may_aug",
                              well_type="Dug Well", lat=14.,lon=79.,start=6.,
                              end=[7., 9., 8., 20., 30., 55.]))
    frame["change"] = frame.end - frame.start
    result = study.features(frame)
    assert result.historyChange.iloc[:2].isna().all()
    assert (result.historyChange.iloc[2:] == 2.).all()
    altered = frame.copy()
    altered.loc[altered.year > 2020, ["end", "change"]] = -990.
    pd.testing.assert_frame_equal(study.features(altered)[study.LOCAL], result[study.LOCAL])
    with pytest.raises(ValueError):
        study.features(pd.concat([frame, frame]))
    with pytest.raises(ValueError):
        study.prediction(result.iloc[:4], result.iloc[4:])


def test_paired_scores_and_large_falls_are_auditable():
    features = report("remote_inputs")
    rolling = features["rolling"]
    assert rolling["overall"]["n"] == features["unseenDistricts"]["overall"]["n"] == 23713
    assert sum(d["n"] for d in features["unseenDistricts"]["folds"].values()) == 23713
    assert rolling["wellsVintage"]["supported"] == 0
    assert rolling["mapsVintage"]["supported"] > 0
    for name in inputs.ARMS:
        assert {x["blockMonths"] for x in rolling["deltaMaeVsCandidate"][name]} == {3, 6, 12}
    external, local = report("remote_cgwb"), report("cgwb_local_study")
    ref = external["byRadius"]["250"]["all"]
    assert ref["n"] == external["featureTest"]["n"] == local["sameCases"]["n"] == 427
    transfer = local["withoutCurrentReading"]
    assert transfer["overall"]["raw"] == ref["raw"]
    assert transfer["overall"]["scaled"] == ref["scaled"]
    assert set(transfer["trainingRounds"]).isdisjoint(external["rounds"])
    assert max(transfer["trainingRounds"]) < min(external["rounds"])
    assert ref["falls2"] == local["sameCases"]["falls2"] == 31
    for q in local["topTenth"]["sameCases"].values():
        assert q["hits"] + q["missed"] == ref["falls2"]
        assert q["hits"] + q["falseAlarms"] == q["review"] == 44
    assert sum(r["n"] for r in local["rounds"].values()) == local["all"]["n"]
    replay = report("sensor_quality_replay")
    assert replay["archiveSha256"] == external["sha256"]["sensor_station_daily.json"]
    assert replay["counts"]["review"] < replay["counts"]["snapshots"]
    for k, v in replay["injected"].items():
        assert 0 < v["caught"] <= v["trials"] == replay["comparison300cm"]["injected"][k]["trials"]
