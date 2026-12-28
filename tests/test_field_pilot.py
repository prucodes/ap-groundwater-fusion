"""Test-only values in temporary directories. Never file a reading in the application."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase3_levels"))
import field_pilot as pilot  # noqa: E402

PLAN = pilot.load_plan()
SLOTS = pilot.slots(PLAN)
CLOSED = dt.date(2027, 6, 1)
TEMPLATE = ROOT / "docs" / "field_pilot" / "round.csv"


def visit(code="P01-01", day="2026-12-15", **changes):
    row = dict(SLOTS[code], round_date=day, mp_height_m="0.50", water_below_mp_m="10.50",
               hours_since_pumping="6", well_depth_m="", source_overlap="none")
    row.update(changes)
    return row


def sheet(tmp_path, *rows, filename="round.csv"):
    path = tmp_path / filename
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_template_is_the_fixed_plan_without_observations():
    with TEMPLATE.open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(SLOTS) == 100
    assert sum(r["owner"] == "observation" for r in rows) == 42
    assert [{k: v for k, v in r.items() if v} for r in rows] == [
        {k: v for k, v in s.items() if v} for s in SLOTS.values()]
    assert set(rows[0]) == set(pilot.FIELDS) | {"source_overlap"}


@pytest.mark.parametrize("key", ["rounds", "predictions", "mandals", "plannedAt", "wellsPerMandal"])
def test_plan_drift_fails_closed(tmp_path, monkeypatch, key):
    (tmp_path / "field_check.json").write_text(json.dumps({**PLAN, key: None}))
    monkeypatch.setattr(pilot, "APP", tmp_path)
    with pytest.raises(ValueError, match="plan mismatch"):
        pilot.load_plan()


@pytest.mark.parametrize("change", [
    {"well_id": "P01-11"}, {"well_id": "SSS-AMA-01"}, {"mandal": "Rolla"},
    {"district": "East Godavari"}, {"village": "Gorantla"}, {"well_type": "dug"},
    {"owner": "private"}, {"round_date": "2026-12-17"}, {"round_date": "20261215"},
    {"round_date": "2026-02-30"}, {"observer": "REDACT"}, {"note": "=REDACT"},
    {"longitude": "80"}, {"latitude": "13"}, {"extra": "value"},
    {"mp_height_m": ""}, {"hours_since_pumping": "-1"}, {"water_below_mp_m": "inf"},
    {"water_below_mp_m": "NaN"}, {"water_below_mp_m": "0.49"}, {"well_depth_m": "9.99"},
    {"well_depth_m": "0"}, {"water_below_mp_m": "dry"}, {"source_overlap": "probably"},
])
def test_refuses_invalid_or_identifying_input_without_echo(tmp_path, change):
    path = sheet(tmp_path, visit(**change))
    with pytest.raises(ValueError, match="file 1, line") as failure:
        pilot.read_batch([path], PLAN, CLOSED)
    assert "REDACT" not in str(failure.value)


def test_round_date_and_stable_well_across_whole_batch(tmp_path):
    first = sheet(tmp_path, visit(day="2026-12-14"))
    second = tmp_path / "second.csv"
    with pytest.raises(ValueError, match="future"):
        pilot.read_batch([first], PLAN, dt.date(2026, 12, 13))
    for other, reason in [
        (visit(day="2026-12-16"), "duplicate"),
        (visit(day="2026-12-29", mp_height_m="0.49"), "changed"),
        (visit(day="2026-12-29", source_overlap="yes"), "changed"),
        (visit(day="2026-12-29", water_below_mp_m="dry", well_depth_m="9"), "exceeds"),
    ]:
        sheet(tmp_path, other, filename=second.name)
        with pytest.raises(ValueError, match=reason):
            pilot.read_batch([first, second], PLAN, CLOSED)
    for other in [visit("P06-01"), visit("P01-02", "2026-12-29")]:
        path = sheet(tmp_path, visit(), other)
        with pytest.raises(ValueError, match="one district"):
            pilot.read_batch([path], PLAN, CLOSED)


def test_dry_unknown_and_pumped_do_not_become_depths(tmp_path):
    path = sheet(tmp_path, visit(water_below_mp_m="DRY", well_depth_m="15"),
                 visit("P01-02", source_overlap="yes"), visit("P01-03", source_overlap=""),
                 visit("P01-04", hours_since_pumping="5.99"), visit("P01-05"))
    early = sheet(tmp_path, visit(day=pilot.ROUNDS[0]), filename="early.csv")
    visits = pilot.read_batch([path, early], PLAN, CLOSED)
    result = pilot.evaluate(PLAN, visits, {}, {}, CLOSED)
    assert result["submittedWells"] == 5 and result["submittedVisits"] == 6
    assert result["excludedVisits"] == dict(dry=1, sourceOverlap=1, unverifiedSource=1,
                                            recentPumping=1, beforePlanFixed=1)
    assert result["pendingOrUnmatched"] == [
        dict(mandal="Amarapuram", target="2026-12", usableWells=1, reason="tooFewWells")]
    assert not result["matchedMandalMonths"]


def test_real_archive_join_one_mandal_month_with_equal_well_weight(tmp_path):
    first, history, _, _ = pilot.archive(PLAN, dt.datetime.now(pilot.IST).date())
    a = sheet(tmp_path, visit(), visit("P01-02", water_below_mp_m="13.50"),
              visit("P01-03", water_below_mp_m="30.50"))
    b = sheet(tmp_path, visit(day="2026-12-29", water_below_mp_m="12.50"), filename="b.csv")
    visits = pilot.read_batch([b, a], PLAN, CLOSED)
    result = pilot.evaluate(PLAN, visits, first, history, CLOSED)
    assert result["matchedMandalMonths"] == 1
    block = next(r for r in result["byTargetAndModel"] if r["target"] == "2026-12" and r["model"].endswith("1.0.0"))
    match, = block["matches"]
    # One vote each for (10 + 12)/2, 13 and 30. Pooling four visits would give 12.5.
    assert (match["panelMedianM"], match["visits"], match["wells"]) == (13, 4, 3)
    assert (match["issued"], match["forecastM"]) == ("2026-10-05", 33.38)
    assert block["panelComparison"]["maeM"] == block["panelComparison"]["biasM"] == 20.38
    assert block["panelComparison"]["paired"] == 1
    assert "P01-" not in json.dumps(result) and "Aladahalli" not in json.dumps(result)
    for date, archive, reason in [(dt.date(2026, 12, 31), first, "openMonth"), (CLOSED, {}, "noFrozenForecast")]:
        waiting = pilot.evaluate(PLAN, visits, archive, history, date)
        assert waiting["pendingOrUnmatched"][0]["reason"] == reason
        assert waiting["matchedMandalMonths"] == 0


def test_earliest_per_version_by_source_never_by_page_or_late_issue(tmp_path):
    def week(date, version, key, source):
        return (dict(issued=date, model=version, fields=["origin", "target", "valueM", "p10M", "p90M"],
                     sourceIds={key: source}, forecasts={key: ["2026-09", "2026-12", 8, None, None]}), date)

    source = pilot.SOURCES["Amarapuram"]
    weeks = [week("2026-12-01", "late", "a", source), week("2026-11-08", "two", "b", source),
             week("2026-11-03", "one", "b", source), week("2026-10-05", "one", "a", source),
             week("2026-10-02", "one", "a", None)]
    first = pilot.select_forecasts(weeks, CLOSED)
    assert len(first) == 2 and first["Amarapuram", "2026-12", "one"]["issued"] == "2026-10-05"
    visits = pilot.read_batch([sheet(tmp_path, visit(), visit("P01-02"), visit("P01-03"))], PLAN, CLOSED)
    result = pilot.evaluate(PLAN, visits, first, {}, CLOSED)
    assert result["matchedMandalMonths"] == 1
    for block in result["byTargetAndModel"]:
        assert block["panelComparison"] == dict(mandalMonths=1, maeM=2, biasM=-2, paired=0,
                                                 pairedMaeM=None, noChangeMaeM=None, banded=0, inBand=None)


def test_readiness_and_cli_failures_leave_prior_files_intact(tmp_path, capsys, monkeypatch):
    out = tmp_path / "report.json"
    assert pilot.main(["--check", "--output", str(out)]) == 0
    original = out.read_bytes()
    result = json.loads(original)
    assert result["weeksVerified"] >= 20 and result["submittedVisits"] == 0
    assert all(r["panelComparison"] is None for r in result["byTargetAndModel"])
    assert pilot.main(["--check", "--output", str(out)]) == 1
    bad = sheet(tmp_path, visit(note="REDACT"))
    data = bad.read_bytes()
    assert pilot.main([str(bad), "--output", str(out)]) == 1
    assert bad.read_bytes() == data and out.read_bytes() == original
    assert "REDACT" not in capsys.readouterr().err
    monkeypatch.setattr(pilot.ledger, "frozen_weeks", lambda: [({"issued": "2026-10-05"}, "wrong")])
    assert pilot.main(["--check", "--output", str(tmp_path / "new.json")]) == 1
    assert not (tmp_path / "new.json").exists()


def test_private_group_and_app_header_without_source_declaration(tmp_path, capsys):
    private = [visit(code, village="Gorantla", well_type="dug") for code in ("P01-08", "P01-09", "P01-10")]
    path = sheet(tmp_path, *private)
    assert len(pilot.read_batch([path], PLAN, CLOSED)) == 3
    private[2]["well_type"] = "bore"
    with pytest.raises(ValueError, match="groups of three"):
        pilot.read_batch([sheet(tmp_path, *private)], PLAN, CLOSED)
    app_row = {k: visit().get(k, "") for k in PLAN["readingFields"]}
    path = sheet(tmp_path, app_row)
    before = path.read_bytes()
    assert pilot.main([str(path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["excludedVisits"] == {"unverifiedSource": 1}
    assert report["submittedVisits"] == 1 and report["matchedMandalMonths"] == 0
    assert path.read_bytes() == before


@pytest.mark.parametrize("damage", ["duplicate", "missing", "empty", "extra", "encoding", "oversize", "quote"])
def test_corrupt_files_reject_the_whole_batch(tmp_path, damage):
    good = sheet(tmp_path, visit())
    raw = good.read_bytes()
    header = raw.splitlines()[0]
    broken = tmp_path / "broken.csv"
    broken.write_bytes({
        "duplicate": header + b",mandal", "missing": header[11:], "empty": header,
        "extra": header + b"\n" + raw.splitlines()[1] + b",other", "encoding": b"\xff",
        "oversize": b" " * 128001, "quote": header + b'\n"unclosed',
    }[damage])
    with pytest.raises(pilot.PilotError, match="file 2"):
        pilot.read_batch([good, broken], PLAN, CLOSED)
    assert good.read_bytes() == raw


def test_ambiguous_current_or_archived_source_is_blocked(monkeypatch):
    monkeypatch.setitem(pilot.SOURCES, "Rolla", pilot.SOURCES["Amarapuram"])
    with pytest.raises(pilot.PilotError, match="source membership"):
        pilot.archive(PLAN, CLOSED)
    monkeypatch.undo()
    week = dict(issued="2026-10-05", model="test", fields=["origin", "target", "valueM", "p10M", "p90M"],
                sourceIds=dict.fromkeys("ab", pilot.SOURCES["Amarapuram"]),
                forecasts=dict.fromkeys("ab", ["2026-09", "2026-12", 8, 7, 9]))
    with pytest.raises(pilot.PilotError, match="ambiguous forecast"):
        pilot.select_forecasts([(week, "test")], CLOSED)


def test_baseline_and_interval_only_use_comparable_panels():
    rows = [dict(forecastM=2, panelMedianM=1, originReferenceM=4, p10M=1, p90M=3),
            dict(forecastM=4, panelMedianM=7, originReferenceM=None, p10M=None, p90M=None)]
    assert pilot.metrics(rows) == dict(mandalMonths=2, maeM=2, biasM=-1, paired=1, pairedMaeM=1,
                                       noChangeMaeM=3, banded=1, inBand=1)


def test_split_round_requires_one_district_file_and_protects_checkout(tmp_path, capsys):
    a = sheet(tmp_path, visit())
    b = sheet(tmp_path, visit("P01-02"), filename="other.csv")
    with pytest.raises(pilot.PilotError, match="combine files"):
        pilot.read_batch([a, b], PLAN, CLOSED)
    before = TEMPLATE.read_bytes()
    assert pilot.main(["--check", "--output", str(TEMPLATE)]) == 1
    assert "outside this checkout" in capsys.readouterr().err
    assert TEMPLATE.read_bytes() == before
