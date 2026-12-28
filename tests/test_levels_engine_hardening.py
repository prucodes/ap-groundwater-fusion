"""Guards for the nowcast hardening: locations, screening, blend, conformal band."""
import csv
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))

engine = pytest.importorskip("build_levels_engine")

HISTORY = os.path.join(ROOT, "phase3_levels", "apwrims", "apwrims_gw_history.csv")
GEOMETRY = os.path.join(ROOT, "app", "data", "ap_map_geometry.json")
ALIASES = os.path.join(ROOT, "phase3_levels", "data", "mandal_boundary_aliases.csv")


def test_alias_table_is_unique_and_points_at_real_boundaries():
    geo = json.load(open(GEOMETRY))
    with open(ALIASES) as handle:
        rows = list(csv.DictReader(handle))
    assert rows, "the alias table should not be empty"
    ids = [row["mandal_uuid"] for row in rows]
    assert len(ids) == len(set(ids)), "one alias per source series"
    for row in rows:
        index = int(row["boundary_index"])
        assert 0 <= index < len(geo["mandals"])
        assert geo["mandals"][index]["m"].upper() == row["boundary_mandal"].upper()


def test_every_source_series_gets_a_location():
    """No mandal may be dropped for want of a polygon; 56 of 688 once were."""
    levels = pd.read_csv(HISTORY)
    geo = json.load(open(GEOMETRY))
    locations, basis, _ = engine.resolve_locations(levels, geo)
    assert set(levels.mandal_uuid) <= set(locations)
    assert set(basis.values()) <= {"boundary_exact", "boundary_alias", "district_centroid"}
    # The fallback is a fallback: most mandals still resolve to their own polygon.
    exact = sum(1 for value in basis.values() if value == "boundary_exact")
    assert exact > 0.8 * len(basis)


def test_screening_drops_a_spike_and_keeps_ordinary_months():
    steady = [10.0, 10.2, 10.1, 10.3, 10.2, 10.4, 10.3, 10.5]
    levels = steady + [90.0]
    frame = pd.DataFrame({
        "mkey": ["a"] * len(levels),
        "date": [f"2020-{index + 1:02d}" for index in range(len(levels))],
        "level_mbgl": levels,
    })
    frame["lag1"] = frame.level_mbgl.shift(1)
    kept = engine.screen_training_rows(frame)
    assert 90.0 not in set(kept.level_mbgl), "a 80 m single-month jump is not a water table"
    assert len(kept) == len(frame) - 1


def test_depth_bands_cover_the_range_in_order():
    index = engine.depth_band_index([1.0, 7.0, 15.0, 25.0, 120.0])
    assert list(index) == [0, 1, 2, 3, 4]
    assert engine.band_label(0) == "0-5m"
    assert engine.band_label(len(engine.BLEND_EDGES) - 2).endswith("m+")


def test_blend_never_loses_to_carrying_the_last_reading_forward():
    rng = np.random.default_rng(0)
    anchor = rng.uniform(25.0, 40.0, 400)          # deep mandals
    actual = anchor + rng.normal(0, 3.0, 400)
    point = anchor + rng.normal(0, 9.0, 400)       # a model that is worse than doing nothing
    weights = engine.blend_weights(actual, anchor, point)
    _, blended, _ = engine.apply_blend(weights, anchor, point - 1, point, point + 1)
    assert np.mean(np.abs(actual - blended)) <= np.mean(np.abs(actual - anchor)) + 1e-9
    assert np.mean(np.abs(actual - blended)) < np.mean(np.abs(actual - point))


def test_conformal_offsets_reach_nominal_coverage_on_their_own_data():
    rng = np.random.default_rng(1)
    actual = rng.normal(10.0, 4.0, 900)
    lower, upper = actual - rng.uniform(0.2, 0.6, 900), actual + rng.uniform(0.2, 0.6, 900)
    miss = rng.random(900) < 0.45                  # a badly under-covering band
    lower[miss] = actual[miss] + 0.5
    upper[miss] = actual[miss] + 1.5
    cohorts = np.array(["hard_rock"] * 450 + ["coastal"] * 450)
    offsets = engine.conformal_offsets(actual, lower, upper, cohorts)
    wide_lower, wide_upper = engine.apply_conformal(offsets, lower, upper, cohorts)
    covered = np.mean((actual >= wide_lower) & (actual <= wide_upper))
    assert covered >= engine.NOMINAL_COVERAGE


def test_the_engine_models_the_change_not_the_level():
    """A level target cannot reach past its training range; the change can."""
    assert "lag1" in engine.NUM
    source = open(os.path.join(ROOT, "phase3_levels", "build_levels_engine.py")).read()
    assert "level_mbgl - train.lag1" in source


def _records():
    return json.load(open(os.path.join(ROOT, "app", "data", "mandal_groundwater_records_v2.json")))["records"]


def test_band_check_is_present_exactly_when_the_two_describe_the_same_month():
    for record in _records():
        observation, nowcast = record.get("observation"), record.get("nowcast")
        comparable = (
            observation is not None
            and nowcast is not None
            and observation["observationPeriod"] == nowcast["targetPeriod"]
        )
        check = record["assessment"]["observationVsModelBand"]
        assert (check is not None) is comparable
        if check:
            assert check["comparedPeriod"] == nowcast["targetPeriod"]


def test_the_band_check_agrees_with_the_numbers_it_was_derived_from():
    checked = 0
    for record in _records():
        check = record["assessment"]["observationVsModelBand"]
        if not check:
            continue
        measured = record["observation"]["latestMeasuredValue"]
        lower, upper = record["nowcast"]["lower"], record["nowcast"]["upper"]
        inside = lower <= measured <= upper
        assert check["outsideModelBand"] is not inside
        assert (check["excessBeyondBandM"] == 0) is inside
        if not inside:
            expected = round(max(lower - measured, measured - upper), 2)
            assert abs(check["excessBeyondBandM"] - expected) <= 0.01
        checked += 1
    assert checked > 500


def test_verify_requires_a_depth_screen_or_a_substantial_band_disagreement():
    """The old rule fired at a flat 8 m, which says nothing about a model whose
    band is 1 m wide in one mandal and 6 m wide in another."""
    flagged = [r for r in _records() if r["assessment"]["monitoringStatus"] == "verify"]
    assert flagged, "some mandal should need checking"
    for record in flagged:
        if record["assessment"].get("depthReviewPeriod"):
            assert "latest_depth_outside_model_range" in record["quality"]["missingFeatures"]
            assert record["quality"]["confidenceClass"] == "not_assessed"
            continue
        check = record["assessment"]["observationVsModelBand"]
        if check is None:
            assert record["identity"]["coverageStatus"] == "measured_only"
            continue
        assert check["outsideModelBand"] is True
        assert check["excessAsShareOfBandWidth"] > engine_foundation_threshold()
    # An in-band estimate can only be flagged for a more recent, screened depth.
    for record in _records():
        check = record["assessment"]["observationVsModelBand"]
        if check and not check["outsideModelBand"] and not record["assessment"].get("depthReviewPeriod"):
            assert record["assessment"]["monitoringStatus"] != "verify"


def engine_foundation_threshold():
    source = open(os.path.join(ROOT, "phase3_levels", "build_phase0_foundation.py")).read()
    line = next(l for l in source.splitlines() if l.startswith("VERIFY_BAND_EXCESS"))
    return float(line.split("=")[1])


FORECAST = os.path.join(ROOT, "phase3_levels", "outputs", "mandal_forecast_3m.json")


def test_released_forecast_targets_three_months_past_its_own_origin():
    bundle = json.load(open(FORECAST))
    assert bundle["horizonMonths"] == 3
    for row in bundle["forecasts"]:
        year, month = (int(part) for part in row["originPeriod"].split("-"))
        month += bundle["horizonMonths"]
        year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
        assert row["targetPeriod"] == f"{year:04d}-{month:02d}"


def test_the_forecast_band_never_claims_more_precision_than_the_model():
    """Calibration can say a band over-covers. On a forward number we widen
    where needed and never narrow."""
    bundle = json.load(open(FORECAST))
    for value in bundle["method"]["conformalWidenM"].values():
        assert value >= 0
    for row in bundle["forecasts"]:
        assert row["lower"] <= row["value"] <= row["upper"]
        assert row["upper"] > row["lower"]


def test_nothing_is_published_beyond_the_horizon_that_earned_it():
    card = json.load(open(os.path.join(ROOT, "app", "data", "model_card.json")))
    release = card["forecastRelease"]
    assert release["releasedHorizons"] == [3]
    assert set(release["releasedHorizons"]) <= set(release["horizonsClearingTheGate"])
    horizons = {h["horizonMonths"]: h for h in card["evaluations"]["directForecast"]["horizons"]}
    released = horizons[3]
    assert released["rollingOriginValidated"] is True
    assert released["releaseBlockers"] == []
    rolling = released["rollingOrigin"]
    assert rolling["beatsBothBaselinesByFivePct"] is True
    assert rolling["everyTerrainCohortImproves"] is True
    for horizon, detail in horizons.items():
        if horizon != 3:
            # Unreleased, so it must say why: a blocker, or held by name after clearing the gate.
            held = horizon in release.get("heldHorizons", [])
            assert detail["releaseBlockers"] or held, f"h={horizon} is unreleased and must say why"
            assert not held or horizon in release["horizonsClearingTheGate"]


def test_a_forecast_never_blends_toward_an_anchor_the_model_rejects():
    """A year-ago reading outside the model's own band is describing a
    different regime -- a swapped well, a reporting change -- not the same
    place a year earlier."""
    bundle = json.load(open(FORECAST))
    anchored = [row for row in bundle["forecasts"] if row["anchoredToYearAgo"]]
    model_only = [row for row in bundle["forecasts"] if not row["anchoredToYearAgo"]]
    assert anchored and model_only, "both paths should be exercised by real data"
    # Nothing may be dragged more than the band's own width away from where the
    # mandal stands today without the band widening to admit it.
    for row in bundle["forecasts"]:
        move = abs(row["value"] - row["originLevelMbgl"])
        if move > (row["upper"] - row["lower"]):
            assert row["lower"] <= row["value"] <= row["upper"]


def _discontinuities():
    path = os.path.join(ROOT, "phase3_levels", "data", "mandal_series_discontinuities.csv")
    with open(path) as handle:
        return list(csv.DictReader(handle))


def test_no_feature_reaches_across_a_step_in_the_series():
    """A lag that straddles the step is a reading of a different well."""
    rows = _discontinuities()
    assert rows, "the reviewed discontinuity table should not be empty"
    frame = engine.build_frame()
    for row in rows:
        own = frame[frame.mkey == row["mandal_uuid"]]
        if own.empty:
            continue
        after = own[own.date >= row["regime_start"]]
        for _, record in after.iterrows():
            for offset, column in ((1, "lag1"), (12, "lag12")):
                year, month = (int(part) for part in record.date.split("-"))
                month -= offset
                year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
                if f"{year:04d}-{month:02d}" < row["regime_start"]:
                    assert pd.isna(record[column]), (
                        f"{row['mandal']} {record.date} {column} reaches before the step"
                    )


def test_history_entirely_on_one_side_of_a_step_is_kept():
    """Only straddling lags go. A mandal's older history is still usable."""
    frame = engine.build_frame()
    for row in _discontinuities():
        own = frame[frame.mkey == row["mandal_uuid"]]
        before = own[own.date < row["regime_start"]]
        if len(before) > 24:
            assert before.lag12.notna().mean() > 0.8, f"{row['mandal']} lost its own older history"


def test_a_mandal_that_just_stepped_is_not_modelled_from_the_old_well():
    nowcasts = json.load(open(os.path.join(
        ROOT, "phase3_levels", "outputs", "mandal_nowcasts_v2.json")))
    published = {row["sourceSeriesId"]: row for row in nowcasts["mandals"]}
    for row in _discontinuities():
        published_row = published.get(row["mandal_uuid"])
        if published_row is None:
            continue
        assert published_row["as_of"] >= row["regime_start"], (
            f"{row['mandal']} is published as of {published_row['as_of']}, "
            f"before its step at {row['regime_start']}"
        )


def test_power_does_not_fill_a_month_chirps_has_not_published(tmp_path, monkeypatch):
    """16 Dec 2026: POWER's November arrived before CHIRPS's and reached the
    mandals its name join finds, leaving November half filled. The month should
    stay rain-pending for everyone until CHIRPS publishes it."""
    data = tmp_path / "data"
    data.mkdir()
    pd.DataFrame({
        "boundary_index": [0, 0], "district": ["D", "D"], "mandal": ["A", "A"],
        "date": ["2026-09", "2026-10"], "rain_mm": [100.0, 50.0],
    }).to_csv(data / "mandal_rain_history_chirps.csv", index=False)
    pd.DataFrame({
        "district": ["D", "D", "D"], "mandal": ["B", "B", "B"],
        "date": ["2026-09", "2026-10", "2026-11"], "rain_mm": [90.0, 40.0, 5.0],
    }).to_csv(data / "mandal_rain_history.csv", index=False)
    monkeypatch.setattr(engine, "HERE", str(tmp_path))
    lv = pd.DataFrame({
        "mkey": ["a", "a", "a", "b", "b", "b"],
        "districtkey": [engine.identity_norm("D")] * 6,
        "namekey": [engine.identity_norm(n) for n in "AAABBB"],
        "date": ["2026-09", "2026-10", "2026-11"] * 2,
    })
    # Mandal b has no polygon of its own; CHIRPS's district mean covers its
    # September and October, and only POWER has a November for it.
    rain = engine.rainfall_series(lv, None, {"a": 0})
    assert rain.tolist()[:2] == [100.0, 50.0]
    assert rain.tolist()[3:5] == [100.0, 50.0]
    assert pd.isna(rain.iloc[2]) and pd.isna(rain.iloc[5]), "November should be rain-pending for every mandal"


def test_every_row_has_rainfall_and_it_comes_from_the_finer_product():
    """POWER joins by name and misses one row in seven; CHIRPS is keyed to the
    boundary and reaches all of them."""
    chirps = os.path.join(ROOT, "phase3_levels", "data", "mandal_rain_history_chirps.csv")
    assert os.path.exists(chirps), "the model's rainfall source should be in the repo"
    table = pd.read_csv(chirps)
    assert set(table.columns) >= {"boundary_index", "date", "rain_mm"}
    # Keyed by boundary, because sixteen district/mandal name pairs repeat.
    assert not table.duplicated(["boundary_index", "date"]).any()
    frame = engine.build_frame()
    # APWRIMS posts a month within days and CHIRPS about three weeks after it,
    # so the newest month may arrive before its rain. Only that month may lack
    # it: any month the rainfall record covers must reach every row.
    covered = frame.loc[frame.rain_1m.notna(), "date"].max()
    missing = frame[frame.rain_1m.isna()]
    assert (missing.date > covered).all(), "a month the rainfall record covers was left without rainfall"
    assert missing.date.nunique() <= 1, f"rainfall is more than a month behind: {sorted(missing.date.unique())}"
    assert covered >= min(table.date.max(), frame.date.max()), "rows stop reading rain before the CHIRPS record ends"
    assert frame.rain_1m.dropna().between(0, 3000).all()


def test_power_still_stands_behind_chirps():
    """A CHIRPS outage should degrade the model, not break the pipeline."""
    source = open(os.path.join(ROOT, "phase3_levels", "build_levels_engine.py")).read()
    assert "mandal_rain_history_chirps.csv" in source
    assert "mandal_rain_history.csv" in source
    assert source.index("mandal_rain_history_chirps.csv") < source.index(
        'power_path = os.path.join(HERE, "data", "mandal_rain_history.csv")'
    ), "CHIRPS is tried first, POWER fills what it cannot"


def test_the_aquifer_label_is_a_district_proxy_and_says_so():
    """The label is not corrected from the yield -- reclassifying was measured
    and did not earn it -- so the card has to admit what the label is."""
    review = os.path.join(ROOT, "phase3_levels", "data", "mandal_aquifer_review.csv")
    assert os.path.exists(review)
    with open(review) as handle:
        rows = list(csv.DictReader(handle))
    assert rows, "the review list should not be empty while the proxy is in use"
    for row in rows:
        assert row["labelled_aquifer"] != row["implied_by_yield"]
        assert 0 < float(row["specific_yield"]) < 1
    card = json.load(open(os.path.join(ROOT, "app", "data", "model_card.json")))
    limits = " ".join(card["knownLimitations"])
    assert "aquifer_type is assigned from a list of districts" in limits
    assert "mandal_aquifer_review.csv" in limits


def test_the_band_is_calibrated_by_season_not_just_terrain():
    """One offset pooled over twelve months is sized for an average month, and
    a published nowcast targets exactly one. Backtesting the publishing path, a
    pooled offset gave 74.7% coverage on a July target and 85.1% on a May one."""
    assert engine.season_of(["2026-07"])[0] == "monsoon"
    assert engine.season_of(["2026-11"])[0] == "post_monsoon"
    assert engine.season_of(["2026-02"])[0] == "rabi"
    assert engine.season_of(["2026-04"])[0] == "summer"
    card = json.load(open(os.path.join(ROOT, "app", "data", "model_card.json")))
    widen = card["evaluations"]["temporalNowcast"]["calibration"]["conformalWidenM"]
    seasonal = [key for key in widen if "|" in key]
    assert len(seasonal) >= 8, "the band should be calibrated per aquifer AND season"
    # And the broader aquifer-only offset must survive as the fallback for a
    # cohort too small to take a quantile from.
    assert any("|" not in key for key in widen)


def test_a_small_calibration_cohort_borrows_rather_than_invents():
    """A season with too few rows takes the aquifer-wide offset instead of a
    quantile drawn from a handful of them."""
    big, small = 200, 100          # small sits under MIN_CALIBRATION_ROWS
    actual = np.zeros(big + small)
    # The large season's band is generous, the small one's misses badly.
    lower = np.concatenate([np.full(big, -1.0), np.full(small, 4.0)])
    upper = np.concatenate([np.full(big, 1.0), np.full(small, 9.0)])
    cohorts = np.array(["hard_rock|monsoon"] * big + ["hard_rock|summer"] * small)
    broad = np.array(["hard_rock"] * (big + small))
    offsets = engine.conformal_offsets(actual, lower, upper, cohorts, fallback=broad)
    assert offsets["hard_rock|summer"] == offsets["hard_rock"], "the small season borrows"
    assert offsets["hard_rock|monsoon"] != offsets["hard_rock|summer"], "the large one does not"
    assert offsets["hard_rock|monsoon"] < offsets["hard_rock|summer"]
