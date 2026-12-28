"""May-only forecasts must not use later readings, later publications or implicitly refit a prior issue."""

from datetime import datetime
from pathlib import Path
import shutil
import sys
import numpy as np
import pandas as pd
import pytest
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import local_telemetry as telemetry  # noqa: E402
import may_horizon as mh  # noqa: E402
import three_month_monitor as trial  # noqa: E402
import fetch_weekly as weekly  # noqa: E402


def test_observations_after_day24_cannot_enter_that_month():
    times = pd.date_range("2025-05-01", periods=61 * 4, freq="6h")
    x = pd.DataFrame(dict(site=1, time=times, raw=-6.0 - np.arange(len(times)) * 0.001))
    locs = pd.DataFrame({"site": [1]})
    a = telemetry.describe(x, locs, through_day=24)
    assert a.ok.all() and a.n.tolist() == [96, 96] and a.max_gap.max() == 1
    x.loc[x.time >= "2025-05-25", "raw"] = -30.0
    b = telemetry.describe(x, locs, through_day=24)
    pd.testing.assert_frame_equal(a.iloc[:1], b.iloc[:1])
    assert not b.ok.iloc[1]  # A real jump at the start of June still matters.


def test_no_future_dates_in_weather_and_issue():
    wx = mh.weather()
    may = wx[wx.month.isin(["2024-05", "2025-05", "2026-05"])]
    assert may.groupby("month").size().tolist() == [670, 670, 670]
    assert may.available_day.max() <= 15
    assert wx.t.min() == mh.period("2018-05")
    assert mh.network("prior").t.max() <= mh.period("2025-12")
    assert pd.read_csv(mh.STORE / "historical_pairs.csv.gz").year.max() == 2016
    assert (
        pd.to_datetime(mh.network("early")["last"], format="mixed").dt.day.max() == 24
    )
    assert np.allclose(may.daily_anomaly * 92, may.rain_anomaly_mm)


def test_censor_future_telemetry_and_weather():
    x = mh.network("cg")
    wx = mh.weather()
    cut = mh.period("2025-05")
    with threadpool_limits(limits=1):
        a, _ = mh.forecast(x, x, wx, cut, ablate=False)
        # No target-month membership, readings or later climate runs in the comparison copy.
        no_future = x[x.t <= cut]
        b, _ = mh.forecast(no_future, no_future, wx[wx.t <= cut], cut, ablate=False)
    pd.testing.assert_frame_equal(a, b)
    assert a.last_label.max() <= cut


def test_partial_training_uses_only_complete_past_labels():
    cut = mh.period("2026-05")
    x = mh.network("cg")
    early = mh.network("early")
    with threadpool_limits(limits=1):
        a, _ = mh.forecast(early, x, mh.weather(), cut, partial=True, ablate=False)
        b, _ = mh.forecast(
            early[early.t <= cut],
            x[x.t < cut],
            mh.weather(),
            cut,
            partial=True,
            ablate=False,
        )
    pd.testing.assert_frame_equal(a, b)
    assert a.last_label.max() < cut


def test_calendar_issue_is_immutable(tmp_path):
    folder = trial.ROOT / "2026-12"
    target = tmp_path / folder.name
    shutil.copytree(folder, target)
    saved, doc = trial.read_archives(tmp_path)[0]
    assert doc["target"] == "2027-03" and doc["research_only"]
    assert not trial.issue(tmp_path, datetime(2026, 12, 30, tzinfo=trial.IST), True)
    assert not trial.issue(tmp_path, datetime(2027, 5, 24, tzinfo=trial.IST), True)
    assert not trial.issue(tmp_path, datetime(2027, 5, 30, tzinfo=trial.IST), False)
    for kind in ("cg", "state"):
        rows = pd.read_csv(saved / f"{kind}.csv")
        assert rows.boundary.nunique() == doc[kind] and (rows.last_label < rows.t).all()
        assert (rows.low <= rows.predicted_depth).all() and (
            rows.predicted_depth <= rows.high
        ).all()
    (saved / "cg.csv").write_text("changed")
    with pytest.raises(ValueError, match="Changed"):
        trial.read_archives(tmp_path)


def test_no_early_credit_or_partial_scoring():
    sites = pd.read_csv(trial.ROOT / "2026-12/cg-sites.csv", dtype={"site": str})
    sites = sites[sites.boundary == sites.boundary.value_counts().idxmax()]
    assert len(sites) > 1
    cut = mh.period("2026-12")
    readings = pd.concat(
        [sites.assign(t=cut + i, depth=3.0 + i) for i in range(4)], ignore_index=True
    )
    assert trial.score(sites, readings, cut, cut + 3) is None
    result = trial.score(sites, readings, cut, cut + 4)
    assert result.complete.all() and result.actual.iloc[0] == 3
    partial = trial.score(sites, readings.iloc[:-1], cut, cut + 4)
    assert not partial.complete.any() and partial.level_error.isna().all()


def test_optional_weekly_step_follows_existing_models():
    commands = [item[1][1] for item in weekly.STEPS if len(item[1]) > 1]
    jobs = [Path(s).name for s in commands]
    assert jobs.index("three_month_monitor.py") > jobs.index("monitor_local.py")
    job = next(
        x
        for x in weekly.STEPS
        if any(s.endswith("three_month_monitor.py") for s in x[1])
    )
    assert "--online" in job[1] and not job[2]
