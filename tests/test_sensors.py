"""Today's water table from the State's sensors (phase3_levels/fetch_apwrims_sensors.py)."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = json.load(open(os.path.join(ROOT, "app", "data", "gw_sensors.json")))
HISTORY = json.load(open(os.path.join(ROOT, "app", "data", "gw_sensors_history.json")))


def test_the_state_figures_add_up_from_the_stations():
    st = DATA["state"]
    active = [s for s in DATA["stations"] if s[7] is not None and s[7] <= DATA["activeHours"]]
    assert len(active) == st["active"] and len(DATA["stations"]) == st["stations"]
    assert st["deeperThanYearAgo"] + st["shallowerThanYearAgo"] <= st["compared"] <= st["active"]


def test_the_counts_are_what_the_page_recounts_from_the_published_figures():
    # This Week's map recounts the stations it draws; a sensor exactly 0.10 m from its year-ago
    # reading must land on the same side in both, whatever floating point makes of the subtraction.
    import sys
    sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))
    from fetch_apwrims_sensors import moved
    assert moved(1.23, 1.13) == 0 and moved(1.56, 1.46) == 0 and moved(2.18, 2.28) == 0
    assert moved(1.24, 1.13) == 1 and moved(1.12, 1.23) == -1
    active = [s for s in DATA["stations"] if s[7] is not None and s[7] <= DATA["activeHours"] and s[6] is not None]
    sides = [moved(s[5], s[6]) for s in active]
    st = DATA["state"]
    assert (sides.count(1), sides.count(-1), len(sides)) == (st["deeperThanYearAgo"], st["shallowerThanYearAgo"], st["compared"])
    mandals = sum(1 for m in DATA["mandals"] if m[3] is not None and moved(m[2], m[3]) > 0)
    assert mandals == st["mandalsDeeperThanYearAgo"]


def test_a_sensor_is_only_ever_set_against_itself():
    # No field compares a sensor with the hand-read record: the two networks stand in different wells.
    assert all(len(m) == 4 for m in DATA["mandals"])
    assert "deepestMay" not in json.dumps(DATA) and "PastRecord" not in json.dumps(DATA["state"])


def test_the_history_keeps_one_point_a_day():
    days = [d[0] for d in HISTORY["days"]]
    assert days == sorted(set(days))
    assert HISTORY["days"][-1][2] == DATA["state"]["medianM"]


def test_the_compact_summary_is_the_same_reading_as_the_full_file():
    # The sidebar and page briefs read the compact file; both must describe one fetch.
    compact = json.load(open(os.path.join(ROOT, "app", "data", "gw_sensors_state.json")))
    assert compact["latestReading"] == DATA["latestReading"]
    assert compact["state"] == DATA["state"]


def test_screened_snapshot_and_archive_reconcile():
    import sys
    from collections import Counter
    sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))
    import sensor_archive
    from sensor_quality import valid_depth

    q, s = DATA["quality"], DATA["state"]
    assert q["received"] == q["held"] + q["stale"] + s["active"]
    assert s["stations"] == q["received"] - q["held"]
    assert s["compared"] >= 800
    assert len({tuple(r[:3]) for r in DATA["stations"]}) == s["stations"]
    for row in DATA["stations"]:
        assert valid_depth(row[5]) and (row[6] is None or valid_depth(row[6]))
        assert row[7] >= 0
    archive = sensor_archive.load()
    day = archive["days"][sensor_archive.ist_day(DATA["latestReading"])]
    assert len(day["held"]) == q["held"]
    assert dict(Counter(k for item in day["held"] for k in item["reasons"])) == q["heldReasons"]
    assert len({r["station"] for r in q["reviews"]}) == len(q["reviews"]) == q["review"]
    assert dict(Counter(k for item in q["reviews"] for k in item["reasons"])) == q["reasons"]
    assert len(day["reviews"]) == q["review"]
    for item, (idx, reasons) in zip(q["reviews"], day["reviews"]):
        row = DATA["stations"][item["station"]]
        assert item["reasons"] == reasons and row[:3] == archive["stations"][idx][:3]
        assert row[7] <= DATA["activeHours"] and day["level"][idx] is not None


def test_telemetry_guard_separates_bad_records_and_operational_flags():
    import sys
    import datetime as dt
    import pytest
    sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))
    import sensor_archive
    from sensor_quality import prepare

    now = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)
    stamp = now.timestamp() * 1000
    station = dict(name="A", lat=14., lng=79., dt="D", mnm="M", averageLevel=4,
                   lastYearLevel=22, egt=stamp-48*3600000)
    raw = [{"name": "TOTAL"}, station, dict(station, name="B", egt=station["egt"]-1),
           dict(station, name="C", egt=stamp+1), dict(station, name="D", averageLevel=31264.21),
           dict(station, name="E", averageLevel=float("nan")), dict(station, name="F", lat=None),
           dict(station, name="G"), dict(station, name="G", mnm="other"),
           dict(station, name="H", averageLevel=0, lastYearLevel=-999)]
    archive = sensor_archive.empty()
    accepted, latest, q, held = prepare(raw, now, archive, 2, 48)
    assert [s["name"] for s in accepted] == ["A", "B", "H"]
    assert accepted[0]["hours"] == 48 and accepted[1]["hours"] > 48
    assert raw[-1]["lastYearLevel"] == -999 and accepted[-1]["lastYearLevel"] is None
    assert (q["held"], q["review"], q["stale"]) == (6, 2, 1)
    assert q["heldReasons"] == dict(ambiguous_identity=2, invalid_depth=2, invalid_time=1, metadata=1)
    assert q["reasons"] == dict(large_annual_change=1, invalid_year_reference=1, zero_depth=1)
    json.dumps(held, allow_nan=False)
    with pytest.raises(ValueError, match="recent sensors"):
        prepare(raw, now, archive, 3, 48)
    with pytest.raises(ValueError, match="year comparisons"):
        prepare([raw[-1]], now, archive, 1, 48)
    archive["days"]["2026-12-09"] = {}
    with pytest.raises(ValueError, match="predates"):
        prepare(raw, now, archive, 2, 48)


def test_flat_jumps_and_reversals_require_consecutive_days():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))
    from sensor_quality import warnings

    assert warnings(540, [540]*6) == ["flat_week"]
    assert not warnings(540, [540]*5)
    assert not warnings(540, [540]*3 + [None] + [540]*6)
    assert warnings(780, [540]*6) == ["abrupt_change"]
    assert not warnings(780, [None, 540])
    assert not warnings(780, [3126421, 540])
    assert "prior_spike" in warnings(541, [900, 540])
    assert "abrupt_change" not in warnings(780, [540, 660, 525, 630, 500, 640, 490, 610, 510])


def test_telemetry_partial_comparisons_and_fail_closed_publication(monkeypatch, tmp_path):
    import sys
    import datetime as dt
    import pytest
    sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))
    import fetch_apwrims_sensors as feed
    import sensor_archive
    now = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)
    raw = [dict(name=str(i), lat=14., lng=79., dt="D", mnm="M", averageLevel=depth,
                lastYearLevel=ago, egt=now.timestamp()*1000)
           for i,(depth,ago) in enumerate([(2, 4), (10, None), (8, 7)])]
    archive = sensor_archive.empty()
    monkeypatch.setattr(feed, "MIN_ACTIVE", 2)
    monkeypatch.setattr(feed, "locate", lambda stations: [1]*len(stations))
    for name in ["OUT", "HISTORY", "STATE"]:
        monkeypatch.setattr(feed, name, str(tmp_path / name))
    monkeypatch.setattr(sensor_archive, "load", lambda: archive)
    monkeypatch.setattr(sensor_archive, "save", lambda a: None)
    feed.publish(raw, now)
    before = (tmp_path/"OUT").read_bytes()
    data = json.loads(before)
    assert data["state"]["medianM"] == 5 and data["state"]["medianYearAgoM"] == 5.5
    assert data["state"]["compared"] == 2 and data["mandals"] == [[1, 3, 8, None]]
    with pytest.raises(ValueError, match="Too few matched"):
        feed.publish(raw[:2], now)
    with pytest.raises(ValueError, match="regressed"):
        feed.publish([dict(row, egt=row["egt"]-60000) for row in raw], now)
    assert (tmp_path/"OUT").read_bytes() == before
