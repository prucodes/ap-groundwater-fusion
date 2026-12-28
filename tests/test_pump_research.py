"""Scientific and operational gates for the 19-mandal diagnostic, independent of forecasts."""

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import pump_analysis as analysis
import pump_canals as canals
import pump_power as power
import pump_satellite as sat
import pump_trial as trial


def test_native_mask_and_raw_scale():
    mask = np.array(
        [
            np.arange(40),
            [1000] * 20 + [0] * 20,
            [0] * 20 + [1000] * 20,
            [0] * 40,
            [0] * 40,
            [0] * 40,
        ]
    )
    a = np.array([450] * 20 + [150] * 20)
    row = sat.summary(a, mask)
    assert row["irrigated_mm"] == 45 and row["rainfed_mm"] == 15
    assert row["outside_command_mm"] == 45 and row["completed_command_mm"] is None
    a[0] = -9999
    assert sat.summary(a, mask)["irrigated_mm"] is None
    mask[4, 0] = 1001
    with pytest.raises(ValueError):
        sat.summary(a, mask)


def test_residual_keeps_unknown_storage_and_missing_inputs():
    assert np.allclose(
        analysis.residual([10, 60, 100, 5], [100, 0, 20, 0], 50), [0, 10, 80, 5]
    )
    out = analysis.residual([50, 10, 90, 20], [0, np.nan, 0, 0], 50)
    assert np.isnan(out[:3]).all() and out[3] == 20
    assert analysis.residual([20], [0], 0)[0] == 20


def test_release_uses_outlet_time_and_never_manufactures_zero():
    t = dt.datetime(2026, 5, 25, 12, tzinfo=canals.water.IST)

    def check(delta):
        data = {
            "eventGenTs": t.timestamp() * 1000,
            "splitsEventGenTS": (t + dt.timedelta(days=delta)).timestamp() * 1000,
            "splitsDataMap": {"RMC": 0.0},
        }
        body = {
            "major": [
                {"locationName": canals.SAGAR, "reservoirDataMap": {"current": data}}
            ],
            "medium": [],
        }
        return canals.read(json.dumps(body).encode(), t.date(), t)

    first = check(0)
    assert first[0]["cusecs"] == 0 and first[1]["cusecs"] is None
    assert first[2]["cusecs"] is None
    for lag in [-1, 1]:
        assert (
            check(lag)[0]["status"] == "date_held" and check(lag)[0]["cusecs"] is None
        )


def test_unstable_or_duplicate_feeders_and_wrong_month():
    line = "1  11KV AGL1   33/11 KV TEST SS   SEC-DARSI RURAL   PRAKASAM   0.22  215  480  0.18"
    assert len(power.extract(line, "2026-07")) == 1
    assert not power.extract(line + "\n" + line, "2026-07")
    assert not power.extract(line.replace("RURAL", "TOWN"), "2026-07")
    assert not power.extract(line.replace("0.18", "0.23"), "2026-07")
    assert not power.verify_period("AGL SALES in MU FEB-2026", "2026-03")
    frame = power.with_scans()
    ref = frame[frame.month <= "2026-09"]
    fixed, series = power.stable_panel(ref)
    assert fixed.boundary.nunique() == 6 and len(fixed) == 38
    assert series.ag_kwh_per_service.count() == 88
    assert series[series.boundary.isin(analysis.FOCUS)].ag_kwh_per_service.count() == 61
    key = fixed[fixed.boundary == 351].key.iloc[0]
    only = ref[~((ref.key == key) & (ref.month == "2026-08"))]
    changed = power.stable_panel(only)[1]
    held = changed[(changed.month == "2026-08") & (changed.boundary == 351)]
    assert len(held) == 1 and held.ag_kwh_per_service.isna().all()


def test_frozen_evidence():
    d = sat.DATA / "study"
    panel = pd.read_csv(d / "monthly.csv")
    assert len(panel) == 19 * 83 and panel.mandal.nunique() == 19
    assert (
        panel.rain_mm.notna().all()
        and not panel.duplicated(["month", "boundary"]).any()
    )
    assert np.allclose(
        panel.completed_fraction + panel.ongoing_fraction + panel.outside_fraction,
        1,
        atol=0.000002,
    )
    orig = panel.query(
        'month>="2026-06" and month<="2026-08" and boundary in [351,353,357,372]'
    )
    assert len(orig) == 12 and orig.gap_mm.eq(0).all()
    assert not any("pumping_m3" in key for key in panel)
    receipt = pd.read_csv(d / "satellite_receipts.csv", dtype={"generation": str})
    assert receipt.month.nunique() == len(receipt) == 95
    for row in receipt.itertuples():
        raw = json.loads(
            (
                sat.DATA / "satellite" / (row.month + "-" + row.generation + ".json")
            ).read_bytes()
        )
        assert (
            raw["receipt"]["region_sha256"] == row.region_sha256
            and len(raw["rows"]) == 19
        )
        assert raw["mask_sha256"] == sat.digest((sat.DATA / "land.npz").read_bytes())
    metrics = pd.read_csv(d / "comparison.csv")
    assert metrics[metrics["sample"] == "all"].rows.eq(59).all()
    assert metrics[metrics["sample"] == "four"].rows.eq(48).all()


def test_no_time_travel_or_replacement(tmp_path):
    before = dt.datetime(2026, 5, 1, tzinfo=dt.UTC)
    assert analysis.satellites(before).empty
    with pytest.raises(ValueError):
        trial.calendar(before.replace(tzinfo=None))
    assert trial.calendar(dt.datetime(2026, 5, 31, 20, tzinfo=dt.UTC)) == pd.Period(
        "2026-06"
    )
    file = tmp_path / "issued.json"
    trial.lock(file, {"value": 1})
    with pytest.raises(FileExistsError):
        trial.lock(file, {"value": 2})
    file.write_bytes(file.read_bytes().replace(b'"value":1', b'"value":2'))
    with pytest.raises(ValueError, match="Changed"):
        trial.checked(file)


def test_no_scoring_until_complete_or_from_already_known_power(tmp_path):
    stamp = dt.datetime(2026, 12, 28, tzinfo=dt.UTC)
    item = {
        "boundary": 351,
        "station_codes": ["A", "B"],
        "signal": 4.0,
        "contrast": 0.7,
        "rain_only": -9.0,
        "power_reference": 100.0,
    }
    issue = {
        "issued_utc": stamp.isoformat(),
        "month": "2026-11",
        "well_target": "2027-01",
        "records": [item],
    }
    change = pd.DataFrame(
        {
            "boundary": [351, 351],
            "station_code": ["A", "B"],
            "month": ["2027-01"] * 2,
            "decline_m": [2.0, -1.0],
        }
    )
    reported = pd.DataFrame(
        {
            "month": ["2026-11"],
            "boundary": [351],
            "ag_kwh_per_service": [120.0],
            "power_recorded_utc": [stamp.isoformat()],
        }
    )
    later = dt.datetime(2027, 2, 16, tzinfo=dt.UTC)
    trial.score(issue, reported, change, later - dt.timedelta(days=3), tmp_path)
    trial.score(issue, reported, change.iloc[:1], later, tmp_path)
    assert not list(tmp_path.glob("*.json"))
    reported.loc[0, "power_recorded_utc"] = (stamp + dt.timedelta(days=2)).isoformat()
    trial.score(issue, reported, change, later, tmp_path)
    assert trial.checked(tmp_path / "2026-11-351-energy.json")["value"] == 20
    trial.score(issue, reported, change.assign(decline_m=99), later, tmp_path)
    assert trial.checked(tmp_path / "2026-11-351-well.json")["value"] == 0.5


def test_prospective_artifacts_are_independent():
    for path in trial.ROOT.glob("*/*.json"):
        trial.checked(path)
    z = trial.checked(trial.ROOT / "issues/2026-11.json")
    assert z["well_target"] == "2027-01" and z["volume_status"] == "no_metered_target"
    assert len(z["records"]) == 19
    assert sum(r["power_reference"] is not None for r in z["records"]) == 6
    more = trial.checked(trial.ROOT / "context/2026-11.json")
    assert (
        sorted(r["boundary"] for r in more["rows"] if "combined" in r) == analysis.FOCUS
    )


def test_same_day_releases_and_absent_system_data():
    archive = pd.read_csv(sat.DATA / "canals/study.csv")
    assert archive.date.nunique() == 242 and len(archive) == 1210
    assert not archive.duplicated(["date", "system", "outlet"]).any()
    ok = archive.status.eq("reported")
    assert archive.cusecs.notna().equals(ok)
    assert archive.loc[ok, "observed_ist"].str[:10].eq(archive.loc[ok, "date"]).all()
    right = archive[(archive.system == canals.SAGAR) & archive.outlet.eq("RMC")]
    july = right[right.date.str.startswith("2026-07")]
    assert july.cusecs.eq(0).sum() == 29 and july.cusecs.isna().sum() == 2
    august = right[right.date.str.startswith("2026-08")]
    assert august.loc[august.cusecs.gt(0), "date"].min() == "2026-08-27"
    assert august.cusecs.gt(0).sum() == 5
    assert (
        archive.loc[
            archive.system.eq(canals.VEL) & archive.date.lt("2026-09"), "cusecs"
        ]
        .isna()
        .all()
    )


def test_repeat_screen_holds_both_touched_intervals():
    t = pd.DataFrame(
        {
            "station_code": ["A"] * 4,
            "month": ["2026-07", "2026-08", "2026-09", "2026-10"],
            "repeat_hold": [False, True, False, False],
            "median_m": [7.0, 8.0, 8.1, 8.0],
        }
    )
    assert analysis.differences(analysis.screened(t)).month.tolist() == ["2026-10"]
    runs = pd.read_csv(sat.DATA / "study/repeated_runs.csv")
    darsi = runs.loc[runs.label.eq("Darsi_3") & runs.month.eq("2026-08")].iloc[0]
    assert darsi.samples == 62 and darsi.reading_m == 8.43
    assert len(runs) == 57 and runs.station_code.nunique() == 7
    p = pd.read_csv(sat.DATA / "study/monthly.csv")
    q = p[p.month.eq("2026-08") & p.boundary.eq(351)].iloc[0]
    assert q.decline_m > 2 and pd.isna(q.screened_decline_m)


def test_every_published_research_pair_matches_the_same_site_and_month():
    study = sat.DATA / "study"
    sites = pd.read_csv(study / "site_months.csv")
    panel = pd.read_csv(study / "monthly.csv").set_index(["boundary", "month"])
    for held, label in [(False, ""), (True, "screened_")]:
        g = sites[~sites.repeat_hold] if held else sites
        amounts = g.pivot(index="month", columns="station_code", values="median_m")
        change = amounts.reindex(
            pd.period_range(amounts.index.min(), amounts.index.max(), freq="M").astype(
                str
            )
        ).diff()
        by_station = (
            g.drop_duplicates("station_code").set_index("station_code").boundary
        )
        for b, rows in panel.groupby(level="boundary"):
            target = rows.droplevel("boundary")
            values = change.reindex(
                index=target.index, columns=by_station[by_station == b].index
            )
            assert np.array_equal(
                values.count(axis=1).to_numpy(),
                target[label + "sites"].fillna(0).to_numpy(),
            )
            assert np.allclose(
                values.median(axis=1),
                target[label + "decline_m"],
                equal_nan=True,
                atol=1.1e-6,
            )
