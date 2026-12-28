"""Safeguards for the independent mandal study."""

import hashlib
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd
import pytest
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import local_forecast as model  # noqa: E402
import local_power as power  # noqa: E402
import local_telemetry as tele  # noqa: E402
import monitor_local as monitor  # noqa: E402
from evaluate_local_power import inputs  # noqa: E402

DATA = model.DATA


def test_fractional_map_and_frozen_cohort():
    geology = pd.read_csv(DATA / "aquifers.csv")
    assert len(geology) == 670 and geology.mandal_id.is_unique
    assert geology.filter(regex="^frac_").sum(axis=1).between(0.9, 1.002).all()
    assert geology.rock_share.between(0, 1.002).all()
    fixed = pd.read_csv(DATA / "fixed.csv")
    event = fixed.cgwb_change_m >= 2
    assert len(fixed) == 308 and event.sum() == 33
    assert not (event & (fixed.parallel_change_m >= 2)).any()
    assert (event & fixed.aquifer_type.eq("hard_rock")).sum() == 13
    assert not fixed.duplicated(["year", "boundary"]).any()


def test_six_hourly_quality():
    t = pd.date_range("2025-04-01", periods=120, freq="6h")
    raw = pd.DataFrame({"time": t, "raw": -4 - np.arange(len(t)) * 0.001, "site": 1})
    full = pd.concat(
        [
            raw,
            raw,
            raw.assign(site=2, raw=1),
            raw.assign(site=3, raw=-4),
            raw.assign(
                site=4, raw=np.where(np.arange(len(t)) < 56, -4.0, raw.raw - 11)
            ),
        ]
    )
    m = tele.describe(full, pd.DataFrame({"site": [1, 2, 3, 4]})).set_index("site")
    assert m.loc[1, "ok"] and m.loc[1, "n"] == 120 and 4 < m.loc[1, "median_m"] < 4.2
    assert "sign_or_range" in m.loc[2, "hold"]
    assert "flat" in m.loc[3, "hold"] and "step" in m.loc[4, "hold"]


def test_bad_refresh_preserves_existing(tmp_path):
    path = tmp_path / "cache.csv.gz"
    path.write_bytes(b"untouched")
    with pytest.raises(ValueError):
        tele.publish(pd.DataFrame(columns=["site", "month", "lat", "lon", "ok"]), path)
    assert path.read_bytes() == b"untouched"


def test_no_future_feature_or_membership_leak():
    cutoff = model.period("2025-07")
    x = model.history(model.observations("cg"))
    early = x[x.origin <= cutoff].copy()
    for k in (1, 2, 3):
        early.loc[early.origin + k > cutoff, f"ahead{k}"] = np.nan
    with threadpool_limits(limits=1):
        a = model.fit_window(model.window(x, 1), cutoff)
        b = model.fit_window(model.window(early, 1), cutoff)
    assert a.actual.notna().any() and b.actual.isna().all()
    assert a.trained_to.max() <= cutoff
    pd.testing.assert_frame_equal(model.summarize(a), model.summarize(b))
    assert (a.lower_m <= a.predicted_m).all() and (a.upper_m >= a.predicted_m).all()
    assert a.risk.between(0, 1).all()


def test_separate_well_classes():
    a = model.observations("ap")
    assert set(a.completion) == {"shallow", "deep"}
    assert a.groupby("site").completion.nunique().max() == 1
    a = a[a.month >= "2023-01"]
    with pytest.raises(ValueError, match="construction class"):
        model.fit_window(model.window(model.history(a), 3), model.period("2024-05"))


def test_issue_is_immutable_and_cannot_score_open_month(tmp_path):
    ledger = DATA / "issued"
    status = json.loads((DATA / "status.json").read_text())
    for name, digest in status["archives"].items():
        assert hashlib.sha256((ledger / name).read_bytes()).hexdigest() == digest
    path = next(ledger.glob("local-1-cg-*-3.csv"))
    calls = pd.read_csv(path)
    t = int(calls.target.iloc[0])
    assert (calls.trained_to <= calls.origin).all()
    x = model.history(model.observations("cg"))
    old = tmp_path / path.name
    old.write_bytes(b"frozen")
    monitor.issue(x, "cg", 3, calls.issued.iloc[0], tmp_path)
    assert old.read_bytes() == b"frozen"
    first = calls.iloc[:1]
    rows = pd.concat(
        [first.assign(origin=t - i, depth=first.start + 2.5) for i in (0, 1, 2)]
    )
    assert not monitor.score(first, rows, t).complete.any()
    result = monitor.score(first, rows, t + 1)
    assert result.complete.all() and result.observed.iloc[0] == pytest.approx(2.5)
    assert not monitor.score(first, rows[rows.origin != t - 1], t + 1).complete.any()


def test_public_power_ratios_and_lag():
    text = "\n".join(
        f"{i}  11KV F{i}  33/11 KV Guntupalli Sub Station  SEC-PC PALLE  MARKAPURAM  0.2  12  40  {v}"
        for i, v in enumerate([0.1, 0.1, 0.1, 0.4])
    )
    m = power.extract(text, "2026-06", power.lookup())
    assert m.boundary.tolist() == [381] and m.feeders.tolist() == [3]
    assert m.free_share.iloc[0] == pytest.approx(0.5)
    assert power.extract(text + "\n" + text, "2026-06", power.lookup()).empty
    assert power.discover('<a href="https://elsewhere.test/file.pdf">') == {}
    o = model.period("2026-06")
    right = inputs(pd.DataFrame({"origin": [o, o + 1, o + 2], "boundary": 381}), m)
    assert list(right.origin) == [o + 2]
    assert pd.read_csv(power.POWER).free_share.between(0, 1).all()
    with pytest.raises(ValueError):
        inputs(pd.DataFrame(), m, 0)


def test_final_week_needs_five_good_days_and_ignores_the_next_month():
    q = pd.DataFrame(
        {
            "date": pd.date_range("2026-07-25", periods=14, freq="D"),
            "site": 1,
            "dep": [5.0] * 7 + [35.0] * 7,
            "swing": 0.2,
            "daily_valid": [3] * 5 + [2] * 2 + [4] * 7,
        }
    )
    q["month"] = q.date.dt.strftime("%Y-%m")
    latest = tele.recent(q).set_index("month")
    assert latest.loc["2026-07", "end7"] == 5
    assert latest.loc["2026-07", "recent_days"] == 5
    assert pd.isna(tele.recent(q.iloc[1:]).set_index("month").loc["2026-07", "end7"])


def test_recent_training_ignores_later_readings():
    cut = model.period("2026-07")
    x = model.observations("cg")
    with threadpool_limits(limits=1):

        def forecast(x):
            z = model.window(model.history(x), 1)
            return model.summarize(model.fit_window(z, cut, recent=True))

        pd.testing.assert_frame_equal(forecast(x), forecast(x[x.month <= "2026-07"]))
