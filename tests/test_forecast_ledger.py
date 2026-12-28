"""The forecast ledger keeps what the site published and scores it honestly."""
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDER = os.path.join(ROOT, "phase3_levels", "build_forecast_ledger.py")
SUMMARY = os.path.join(ROOT, "app", "data", "forecast_ledger.json")
LEDGER = os.path.join(ROOT, "phase3_levels", "data", "forecast_ledger")
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "phase3_weekly_levels.yml")
WEEKLY = os.path.join(ROOT, "phase3_levels", "fetch_weekly.py")


def builder():
    spec = importlib.util.spec_from_file_location("ledger_builder", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def week(issued, forecasts):
    return ({"issued": issued, "source": "test", "model": "m", "sourceIds": {key: key for key in forecasts}, "forecasts": forecasts}, "hash")


def test_a_frozen_week_is_never_rewritten(tmp_path, monkeypatch):
    b = builder()
    monkeypatch.setattr(b, "LEDGER", str(tmp_path))
    payload = {"issued": "2026-10-19", "source": "weekly refresh", "model": "m", "fields": [],
               "forecasts": {"a": ["2026-09", "2026-12", 5.0, 4.0, 6.0]}}
    assert b.write_once(payload)
    changed = dict(payload, forecasts={"a": ["2026-09", "2026-12", 9.9, 9.0, 11.0]})
    assert not b.write_once(changed)
    stored = json.load(open(tmp_path / "2026-10-19.json"))
    assert stored["forecasts"]["a"][2] == 5.0


def test_the_earliest_issued_forecast_is_the_one_scored():
    b = builder()
    weeks = [week("2026-10-19", {"a": ["2026-09", "2026-12", 7.0, 6.0, 8.0]}),
             week("2026-09-28", {"a": ["2026-09", "2026-12", 5.0, 4.0, 6.0]})]
    observed = {"a": {"2026-09": 5.5, "2026-12": 5.2}}
    s = b.summarise(sorted(weeks, key=lambda w: w[0]["issued"]), observed)
    assert s["forecastsTracked"] == 1
    assert s["scored"]["forecasts"] == 1
    assert abs(s["scored"]["maeM"] - 0.2) < 1e-9          # 5.0 against 5.2, not 7.0
    assert s["scored"]["biasM"] < 0                         # forecast shallower: more water than came
    assert abs(s["scored"]["noChangeMaeM"] - 0.3) < 1e-9     # 5.5 at origin against 5.2
    assert s["scored"]["bandCoveragePct"] == 100.0


def test_unmeasured_targets_wait_rather_than_score():
    b = builder()
    s = b.summarise([week("2026-10-19", {"a": ["2026-09", "2026-12", 5.0, 4.0, 6.0]})], {"a": {"2026-09": 5.5}})
    assert s["scored"] is None
    assert s["pendingByTarget"] == {"2026-12": 1}


def test_the_published_summary_lists_every_frozen_week_with_its_hash():
    summary = json.load(open(SUMMARY))
    files = sorted(n for n in os.listdir(LEDGER) if n.endswith(".json"))
    assert summary["weeksFrozen"] == len(files) and summary["kind"] == "prospective_track_record"
    assert [w["issued"] + ".json" for w in summary["weeks"]] == files
    assert all(len(w["sha256"]) == 64 for w in summary["weeks"])
    assert summary["forecastsTracked"] > 0


def test_the_weekly_refresh_keeps_and_commits_the_ledger():
    assert "build_forecast_ledger.py" in open(WEEKLY).read()
    workflow = open(WORKFLOW).read()
    assert "app/data/forecast_ledger.json" in workflow
    assert "phase3_levels/data \\" in workflow  # the frozen weeks live under phase3_levels/data


def test_the_next_test_says_what_the_forecasts_expected_and_how_far_the_water_has_moved(monkeypatch):
    b = builder()
    monkeypatch.setattr(b, "MIN_TO_JUDGE", 2)
    # Two mandals forecast in September from August for November; October is measured, November is not.
    forecasts = {"a": ["2026-08", "2026-11", 4.0, 3.0, 5.0], "b": ["2026-08", "2026-11", 8.0, 7.0, 9.0]}
    observed = {"a": {"2026-08": 5.0, "2026-10": 4.8, "2025-11": 2.0},
                "b": {"2026-08": 9.0, "2026-10": 8.8, "2025-11": 6.0}}
    s = b.summarise([week("2026-09-28", forecasts)], observed)
    t = s["nextTest"]
    assert (t["target"], t["origin"], t["issued"], t["latestMonth"], t["forecasts"]) == ("2026-11", "2026-08", "2026-09-28", "2026-10", 2)
    assert t["expectedChangeM"] == -1.0, "negative is nearer the surface: a 1 m rise expected"
    assert t["soFarChangeM"] == -0.2
    assert t["yearAgoMinusLatestM"] == -2.8, "last November stood nearer the surface than October now"
    # The line the month is read along: the median mandal since August, for each month read (no September here).
    assert t["path"] == [{"month": "2026-10", "changeM": -0.2, "mandals": 2}]
    # Once November is measured, the same figures move into the month's score.
    observed["a"]["2026-11"], observed["b"]["2026-11"] = 4.7, 8.7
    scored = b.summarise([week("2026-09-28", forecasts)], observed)
    assert scored["nextTest"] is None
    month = scored["byTarget"]["2026-11"]
    assert (month["origin"], month["expectedChangeM"], month["measuredChangeM"], month["yearAgoMinusMeasuredM"]) == ("2026-08", -1.0, -0.3, -2.7)
    assert [(p["month"], p["changeM"]) for p in month["path"]] == [("2026-10", -0.2), ("2026-11", -0.3)], "the path ends on the measured month"


def test_score_follows_the_original_series_when_a_page_moves_or_changes_wells():
    b = builder()
    original = week("2026-09-20", {"old": ["2026-08", "2026-11", 21.0, 20.0, 22.0]})
    original[0]["sourceIds"] = {"old": "source1"}
    newer = week("2026-10-12", {"new": ["2026-08", "2026-11", 27.0, 22.0, 32.0],
                               "old": ["2026-08", "2026-11", 5.0, 4.0, 6.0]})
    newer[0]["sourceIds"] = {"old": "source2", "new": "source1"}
    newer[0]["model"] = "m2"
    result = b.summarise([original, newer], {
        "source1": {"2026-08": 20, "2026-11": 27},
        "source2": {"2026-08": 4, "2026-11": 6},
    })
    assert result["forecastsTracked"] == 2
    assert result["scored"]["byModel"] == {"m": 1, "m2": 1}
    assert result["scored"]["maeM"] == 3.5
    assert result["byVersion"]["m"]["scored"]["maeM"] == 6.0
    assert result["byVersion"]["m2"]["scored"]["maeM"] == 0.5
    assert result["byVersion"]["m2"]["scored"]["forecasts"] == 2
    assert result["scored"]["withinOneMetre"] == 1
    assert result["scored"]["withinTwoMetres"] == 1
    assert result["byOriginDepth"]["20plus"]["overFiveMetres"] == 1


def test_late_and_unmatched_entries_cannot_improve_the_score():
    b = builder()
    frozen = week("2026-11-01", {"a": ["2026-08", "2026-11", 5, 4, 6],
                                 "b": ["2026-07", "2026-10", 5, 4, 6],
                                 "c": ["2026-09", "2026-12", 5, 4, 6]})
    frozen[0]["sourceIds"]["c"] = "missing"
    seen = {"a": {"2026-11": 5}, "b": {"2026-10": 5}, "c": {"2026-12": 5}}
    result = b.summarise([frozen], seen)
    assert result["scored"] is None and result["forecastsTracked"] == 0
    assert result["excluded"] == {"unmatchedSource": 1, "lateOnly": 2}


def test_the_published_score_reproduces_from_the_immutable_archive():
    b = builder()
    records = json.load(open(b.RECORDS))["records"]
    actual = b.summarise(b.frozen_weeks(), b.observed_by_source(records))
    saved = json.load(open(SUMMARY))
    for key in ("scored", "byTarget", "byOriginDepth", "byVersion", "pendingByTarget", "excluded", "forecastsTracked"):
        assert actual[key] == saved[key], key
    assert sum(actual["pendingByTarget"].values()) + (actual["scored"] or {}).get("forecasts", 0) == actual["forecastsTracked"]


def test_freeze_records_only_forward_forecasts_and_their_source_ids():
    b = builder()
    def row(mid, target):
        return {"identity": {"mandalId": mid, "joinedSourceSeriesIds": ["well-" + mid]},
                "forecast": {"modelVersion": "v", "releaseStatus": "released", "value": 5,
                             "originPeriod": b.month_add(target, -3), "targetDate": target}}
    payload = b.freeze_payload([row("past", "2026-10"), row("now", "2026-11"), row("future", "2026-12")],
                               "2026-11-09", "test")
    assert list(payload["forecasts"]) == ["future"]
    assert payload["sourceIds"] == {"future": "well-future"}
