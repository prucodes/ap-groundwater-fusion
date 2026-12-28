"""Public hydraulic evidence cannot become an issued groundwater estimate."""

import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import pump_sections as sec
import pump_trial as trial


def test_spelling_and_geography():
    row = "134 11KV BALI REDDYPALEM   33/11 KV K Agraharam Sub Station PONNALURU  PRAKASAM   0.115  248  1212.5  0.058"

    def parse(line):
        return sec.section_rows(line, "2026-02")

    r = parse(row)[0]
    assert (r["boundary"], r["key"], r["services"], r["ag_mu"]) == (
        380,
        "KAGRAHARAM|BALIREDDYPALEM",
        248,
        0.058,
    )
    assert not parse(row.replace("PRAKASAM", "GUNTUR"))
    assert not parse(row.replace("PONNALURU", "PONNUR-RURAL"))
    assert not parse(
        row.replace("PONNALURU", "ADDANKI TOWN").replace("PRAKASAM", "BAPATLA")
    )
    assert parse(row.replace("0.058", "0.181"))[0]["check"] == "range_hold"
    assert {x["check"] for x in parse(row + "\n" + row)} == {"duplicate_hold"}


def test_new_core_independent_of_original_feeders():
    df, monthly = sec.central()
    fixed = pd.read_csv(sec.ROOT / "fixed_feeders.csv")
    old = pd.read_csv(sec.sat.DATA / "study/stable_feeders.csv")
    assert len(old) == 38 and old.boundary.nunique() == 6
    assert fixed.groupby("boundary").size().to_dict() == {
        277: 6,
        337: 5,
        356: 6,
        380: 4,
    }
    assert set(fixed.boundary).isdisjoint(old.boundary)
    s = df.merge(fixed, on=["boundary", "key"], validate="m:1")
    frozen = s[s.month.between("2025-06", "2026-06")]
    assert len(frozen) == 21 * 13
    assert frozen.check.eq("ok").all() and not frozen.duplicated(["month", "key"]).any()
    assert (fixed.maximum <= 1.25 * fixed.minimum).all()
    for r in monthly.itertuples():
        a = s[(s.boundary == r.boundary) & (s.month == r.month) & s.check.eq("ok")]
        assert len(a) == r.expected_feeders >= 3
        assert (
            abs(a.ag_mu.sum() * 1e6 / a.services.sum() - r.ag_kwh_per_service)
            < 0.000051
        )
    # The monthly parser must leave the two short series outside the 13-month core.
    short = sec.short_windows(df)
    assert short.groupby("boundary").size().to_dict() == {341: 6, 349: 6}
    assert set(short.boundary).isdisjoint(fixed.boundary)


def test_public_scans_have_no_synthetic_local_granularity():
    south = sec.south()
    assert south.groupby("division").size().to_dict() == {
        "Gooty": 14,
        "Dhone": 15,
        "Yemmiganur": 15,
        "Hindupur": 13,
    }
    assert "boundary" not in south and south.sum_minus_published_mu.abs().max() <= 0.01
    assert not (south.division.eq("Gooty") & south.month.eq("2026-01")).any()
    assert not (south.division.eq("Hindupur") & south.month.eq("2026-04")).any()
    assert not south.duplicated(["month", "division"]).any()
    assert len({b for _, areas in sec.DIVISIONS.values() for b in areas}) == 7
    groups, brief = sec.southern_sample()
    assert len(groups) == 19
    assert set(brief.group) == {"Yemmiganur", "Gudur_KNL", "Dhone"}
    assert brief.month.nunique() == 3 and len(brief) == 9
    assert brief.feeders.eq(3).all()
    assert groups[groups.group.eq("Gooty")].consistent.sum() == 1


def test_historical_borehole_yields_are_not_farm_pump_or_lift_data():
    x = pd.read_csv(sec.ROOT / "well_yields.csv")
    assert x.annexure_row.is_unique and len(x) == 30
    assert x[x.location.eq("Bollupalli")].historical_yield_lps.tolist() == [2.4, 2.1]
    assert x[x.boundary.eq(357)].historical_yield_lps.isna().sum() == 1
    assert x[x.boundary.eq(372)].historical_yield_lps.tolist() == [0.0, 0.0]
    assert set(x[x.boundary.isin([351, 357])].well_class) == {"PZ"}
    assert not {"efficiency", "discharge_m3", "lift_m"} & set(x.columns)
    z = pd.read_csv(sec.ROOT / "monitoring_depths.csv")
    assert z.loc[z.repeat_hold, "screened_depth_to_water_m"].isna().all()
    assert not z.duplicated(["station_code", "month"]).any()
    assert z[z.label.eq("Darsi_3") & z.month.eq("2026-08")].repeat_hold.item()


def test_new_electricity_issue_respects_cutoffs():
    root = sec.ROOT / "prospective"
    issue = trial.checked(root / "issues/2026-11.json")
    old = trial.checked(trial.ROOT / "issues/2026-11.json")
    prior = [r["boundary"] for r in old["records"] if r["power_reference"] is not None]
    assert len(prior) == 6 and len(issue["records"]) == 4
    assert all(
        not r["station_codes"] and r["boundary"] not in prior for r in issue["records"]
    )
    at = dt.datetime.fromisoformat(issue["issued_utc"])
    _, panel = sec.central()
    assert sec.extend_issue(old, panel, at, False)["records"] == issue["records"]
    assert sec.extend_issue(old, panel, at, True) is None
    assert sec.extend_issue(old, panel, at + dt.timedelta(days=6), False) is None
    late = panel.assign(power_recorded_utc=(at + dt.timedelta(seconds=1)).isoformat())
    assert sec.extend_issue(old, late, at, False) is None


def test_energy_scored_only_from_subsequent_reports(tmp_path):
    issue = trial.checked(sec.ROOT / "prospective/issues/2026-11.json")
    at = dt.datetime.fromisoformat(issue["issued_utc"])
    row = issue["records"][0]
    record = {
        "boundary": row["boundary"],
        "month": "2026-11",
        "ag_kwh_per_service": row["power_reference"] + 20,
        "power_recorded_utc": at.isoformat(),
    }

    def submit():
        trial.score(
            issue,
            pd.DataFrame([record]),
            pd.DataFrame(),
            at + dt.timedelta(days=2),
            tmp_path,
        )

    submit()
    assert not list(tmp_path.iterdir())
    record["power_recorded_utc"] = (at + dt.timedelta(days=1)).isoformat()
    submit()
    record["ag_kwh_per_service"] += 50
    submit()
    assert trial.checked(next(tmp_path.glob("*-energy.json")))[
        "value"
    ] == pytest.approx(20)
    assert len(list(tmp_path.iterdir())) == 1


def test_collect_never_changes_existing_section_receipts():
    files = sorted((sec.ROOT / "sections").glob("*.json"))
    for file in files:
        data = json.loads(file.read_bytes())
        source = json.loads((sec.sat.DATA / "power" / file.name).read_bytes())
        assert source["sha256"] == data["sha256"]
        assert dt.datetime.fromisoformat(
            data["reviewed_utc"]
        ) >= dt.datetime.fromisoformat(data["first_receipt_utc"])
        assert all(r["page"] > 0 and r["month"] == data["month"] for r in data["rows"])


def test_checked_scans_do_not_fill_failed_feeders():
    df, monthly = sec.central()
    scans = df[df.month.isin(["2026-08", "2026-09"])]
    assert len(scans) == 42
    assert len(scans[scans.check.eq("range_hold")]) == 1
    assert set(monthly[monthly.month.eq("2026-08")].boundary) == {337, 356, 380}
    assert set(monthly[monthly.month.eq("2026-09")].boundary) == {356, 380}
    assert (
        round(
            monthly.loc[
                (monthly.month == "2026-08") & (monthly.boundary == 356),
                "ag_kwh_per_service",
            ].item(),
            4,
        )
        == 396.8118
    )


def test_source_and_selected_rows_agree():
    early = pd.read_csv(sec.ROOT / "southern_earlier_checks.csv")
    recent = pd.read_csv(sec.ROOT / "southern_sample.csv")
    original = recent[recent.month.eq("2026-06")]
    comparison = early.merge(
        original, on=["group", "section", "substation"], how="left"
    )
    pairs = comparison[comparison.feeder.eq(comparison.feeder_or_code)]
    assert len(pairs) == 7
    ok = (
        pairs.feeder_mu_x.gt(0)
        & pairs.feeder_mu_x.ge(pairs.assessed_ag_mu_x)
        & pairs.services_x.between(pairs.services_y / 1.25, pairs.services_y * 1.25)
    )
    assert pairs[ok].group.value_counts().max() < 3
    assert len(early[early.assessed_ag_mu.gt(early.feeder_mu)]) == 3
