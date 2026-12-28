"""Scientific invariants for forecasting, calibration, transfer and prospective monitoring."""
import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase3_levels"))
import build_forecast_ledger as ledger
import build_mandal_monitor as monitor
from interval_trial import unequal_bounds
from mandal_trial import VERSION, predict, tm
from score_mandal_trial import assess, bounds, calibration_table, paired_blocks
from series_quality import screened


def read(path):
    return json.loads((ROOT / path).read_bytes())


def test_quarter_cannot_train_on_an_outcome_measured_after_the_first_origin():
    history = pd.DataFrame({"target_date": ["2023-10", "2023-11", "2023-12", "2024-01"]})
    window = pd.DataFrame({"date": ["2023-12", "2023-10", "2023-11"]})
    assert tm.history_at_origin(history, window).target_date.tolist() == ["2023-10"]
    with pytest.raises(ValueError):
        predict(history, window)


def test_gate_evidence_is_chronological_and_matches_the_application():
    direct = read("phase3_levels/outputs/phase0_evaluations.json")["directForecast"]
    card = read("app/data/model_card.json")
    assert direct["horizons"] == card["evaluations"]["directForecast"]["horizons"]
    for horizon in direct["horizons"]:
        roll = horizon["rollingOrigin"]
        for fold in roll.get("origins", []):
            assert fold["lastTrainingTarget"] <= fold["firstOrigin"] < fold["cut"]
        if horizon["horizonMonths"] in card["forecastRelease"]["releasedHorizons"]:
            assert roll["beatsBothBaselinesByFivePct"] and roll["everyTerrainCohortImproves"]


def test_equal_cases_complete_and_no_selective_depth_exclusions():
    report = read("reports/mandal_trial.json")
    n = report["rolling"]["candidate"]["n"]
    assert n > 0 and report["version"] == VERSION
    for split in ("rolling", "fixedSpatial"):
        assert all(v["n"] == n for v in report[split].values())
    for key in ("terrain", "depth", "district", "season", "quarter", "folds"):
        assert sum(v["n"] for v in report[key].values()) == n
    assert report["rolling"]["candidate"]["intervalCases"] == n
    assert read("reports/mandal_trial_replay.json")["all"]["blend"]["n"] == n
    assert read("reports/mandal_interval_trial.json")["all"]["n"] == n


def test_series_audit_separates_same_named_places_and_checks_pairing():
    from replay_mandal_forecast import series_audit
    data = prior(2).assign(district="X", mandal="A", seasonal_base=3., direct=4., local=3.,
                           blend=4., fixedShrink=4., radius=1.)
    report = series_audit(data)
    assert report.months.tolist() == [1, 1]
    assert report.candidate_mae_m.tolist() == [2., 1.]
    assert report.coverage_80_pct.tolist() == [0., 100.]
    with pytest.raises(ValueError):
        series_audit(pd.concat([data, data]))


def test_fall_in_a_water_table_is_positive_change_in_depth():
    from replay_mandal_forecast import drop_check
    sample = pd.DataFrame(dict(cur=[5.] * 4, target=[7, 3, 9, 5], forecast=[7, 8, 4, 3]))
    assert drop_check(sample, "forecast", 2) == dict(
        observed=2, alerts=2, hits=1, missed=1, falseAlarms=1, recallPct=50., precisionPct=50.)
    assert drop_check(sample, "cur", 2)["precisionPct"] is None


def prior(n=200):
    return pd.DataFrame({"date": ["2019-10"] * n, "target_date": "2020-01", "cur": 4.,
                         "target": np.linspace(1, 4, n), "candidate": 3., "lastTrainingTarget": "2019-10",
                         "depth": "under5", "season": "Jan-May", "mkey": range(n)})


def test_calibration_table_reproduces_historical_range_rules():
    data = prior()
    test = data.iloc[:1].assign(date="2020-01")
    cell = calibration_table(data)["cells"]["under5/Jan-May"]
    assert cell["n"] == 200
    assert bounds(data, test).radius.iloc[0] == cell["radius"]
    unequal = unequal_bounds(data, test).iloc[0]
    assert unequal.low == pytest.approx(3 + 2 * cell["lower"])
    assert unequal.high == pytest.approx(3 + 2 * cell["upper"])
    assert calibration_table(prior(149))["cells"] == {}
    for fn in [bounds, unequal_bounds]:
        with pytest.raises(ValueError):
            fn(data, test.assign(date="2019-12"))
    with pytest.raises(ValueError):
        calibration_table(pd.concat([data, data]))


def test_block_sampling_pairs_predictions_and_does_not_resample_individual_mandals():
    data = prior().assign(target=4., cur=7.)
    assert paired_blocks(data, "cur")["percentile95M"] == [-2., -2.]
    assert assess(data, "candidate")["within1Pct"] == 100
    assert assess(data, "candidate")["mae"] == 1
    with pytest.raises(ValueError):
        assess(data.assign(candidate=np.nan), "candidate")


def test_trial_is_never_replaced_or_scored_early(tmp_path):
    f = dict(series="a", target="2027-02", origin="2026-11", point=7, low=5, high=8, support=150,
             published=6, publishedOn="2026-12-01", publishedModel="v1", publishedLow=5, publishedHigh=7,
             flags=[], alternativeLow=4, alternativeHigh=9)
    monitor.append_trial(tmp_path, "2026-12-05", [f])
    with pytest.raises(FileExistsError):
        monitor.append_trial(tmp_path, "2026-12-05", [dict(f, point=8)])
    pairs = monitor.read_trials(tmp_path)
    records = {"a": {"2026-11": 9}}
    names = {"a": "Test"}
    pending = monitor.trial_results(pairs, records, names)
    assert pending["pending"] == {"2027-02": 1} and not pending["candidate"]["overall"]
    records["a"]["2027-02"] = 8
    results = monitor.trial_results(pairs, records, names)
    assert results["candidate"]["overall"]["mae"] == 1
    assert results["published"]["overall"]["mae"] == 2
    assert results["issueTiming"] == {"earlierPublication": 1}
    assert results["published"]["lead"]["60+ days"]["n"] == 1
    assert results["candidate"]["lead"]["30–59 days"]["n"] == 1
    assert results["sameDayScored"] == {}
    matched = {key: (f["publishedOn"], row) for key, (_, row) in pairs.items()}
    assert monitor.trial_results(matched, records, names)["sameDayScored"]["v1"]["published"]["overall"]["n"] == 1
    monitor.append_trial(tmp_path, "2027-01-01", [f])
    with pytest.raises(ValueError):
        monitor.read_trials(tmp_path)


def test_archive_round_trips_and_published_groups_reconcile():
    obj = read("app/data/forecast_monitor.json")
    records = read("app/data/mandal_groundwater_records_v2.json")["records"]
    series = ledger.observed_by_source(records)
    names = {r["identity"]["joinedSourceSeriesIds"][0]: r["identity"]["districtName"]
             for r in records if len(r["identity"]["joinedSourceSeriesIds"]) == 1}
    assert obj["published"] == monitor.published(ledger.frozen_weeks(), series, names)
    official = read("app/data/forecast_ledger.json")["scored"]
    assert obj["published"]["overall"]["n"] == official["forecasts"]
    assert obj["published"]["overall"]["mae"] == official["maeM"]
    for key in ["series", "district", "depth", "season", "lead"]:
        assert sum(r["n"] for r in obj["published"][key].values()) == official["forecasts"]
    trials = monitor.read_trials(monitor.ARCHIVE)
    expected = monitor.trial_results(trials, series, names)
    for k, v in expected.items():
        assert obj["trial"][k] == v
    for name, digest in obj["trial"]["archives"].items():
        assert hashlib.sha256((monitor.ARCHIVE / name).read_bytes()).hexdigest() == digest


def test_screened_outlier_is_held_for_review_until_superseded(tmp_path):
    path = tmp_path / "history.csv"
    path.write_text("mandal_uuid,date,level_mbgl\na,2026-01,8\na,2026-02,61\nb,2026-01,70\nb,2026-02,58\n")
    assert screened(path) == {"a": "2026-02"}
    pending = read("app/data/forecast_monitor.json")["review"]
    for row in read("app/data/mandal_groundwater_records_v2.json")["records"]:
        if any(k in pending for k in row["identity"]["joinedSourceSeriesIds"]):
            assert row["assessment"]["monitoringStatus"] == "verify"
            assert row["assessment"]["depthReviewPeriod"]
            assert row["quality"]["confidenceClass"] != "high"


def test_model_time_matches_current_grace_evidence():
    from refresh_nasa_grace import grace_valid_period
    date = grace_valid_period(read("app/data/nasa_provenance.json"))
    assert read("app/data/dataset_manifest.json")["periods"]["graceValidPeriod"] == date
    assert all(r["signals"]["graceDa"]["validPeriod"] == date
               for r in read("app/data/mandal_groundwater_records_v2.json")["records"])


def test_prior_trial_receipts_must_still_match(tmp_path):
    report = tmp_path / "2026-12-28.json"
    report.write_text("original")
    saved = {report.name: hashlib.sha256(report.read_bytes()).hexdigest()}
    monitor.verify_previous(tmp_path, saved)
    report.write_text("revised")
    with pytest.raises(ValueError):
        monitor.verify_previous(tmp_path, saved)


def test_field_capacity_uses_all_origins_including_unknown_outcomes():
    from mandal_risk_trial import allocate, fit_risk
    frame = pd.DataFrame({"mkey": ["a", "b", "b", "a"], "target_date": ["2026-01"] * 2 + ["2026-02"] * 2,
                          "cur": [5.] * 4, "target": [None, 12., 8., 10.], "risk": [.9, .7, .3, .3]})
    score = allocate(frame, "risk", 10, 5)
    assert score == dict(eligible=4, observed=3, selected=2, selectedAndObserved=1, events=2,
                         hits=1, recallPct=50., precisionPct=100.)
    assert allocate(frame.iloc[::-1], "risk", 10, 5) == score
    with pytest.raises(ValueError):
        fit_risk(frame, frame.assign(date="2025-10"), 5)
    with pytest.raises(ValueError):
        allocate(pd.concat([frame, frame]), "risk", 10, 5)


def test_every_large_published_error_remains_in_the_review():
    from mandal_miss_review import review
    report = review()
    assert len(report) == read("app/data/forecast_ledger.json")["scored"]["overFiveMetres"]
    if len(report):
        assert report.absolute_error_m.min() > 5
        assert not report.duplicated(["series", "target"]).any()


def test_network_check_scores_changes_and_clear_directions_separately():
    from mandal_network_trial import score
    sample = pd.DataFrame({"boundary": [1, 2, 3], "change": [-.5, .3, .8], "cur": [10., 20., 30.]})
    for k in ("candidate", "local", "blend", "target", "seasonal_base"):
        sample[k] = sample.cur - .5
    check = score(sample)
    assert check["pairs"] == 3 and check["clear"] == 2
    assert check["candidate"]["directionPct"] == 50.
    assert check["candidate"]["maeChangeM"] == .7
    assert check["cur"]["directionPct"] is None
    record = read("reports/mandal_network_trial.json")
    assert sum(x["pairs"] for x in record["years"].values()) == record["overall"]["pairs"]
    assert sum(x["clear"] for x in record["windows"].values()) == record["overall"]["clear"]
