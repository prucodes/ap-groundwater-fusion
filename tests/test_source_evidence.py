"""Availability, provenance, no imputation, and cross-network identity safeguards."""

import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import evidence_watch as ew
import evidence_water as water
import evidence_wells as wells

FOLDER = ew.STORE.parent / "study"


def test_delayed_release_revision_failure_and_rollback(tmp_path):
    day = dt.datetime(2024, 5, 29, tzinfo=dt.UTC)

    def save(i, raw):
        def source(url, payload):
            if not raw:
                raise TimeoutError
            return raw, day + dt.timedelta(days=i), "Tue, 01 Jan 2019 00:00:00 GMT"

        poll = ew.Poll(tmp_path, source)
        poll.check("a", "https://example.org/report", lambda b, t: json.loads(b))
        poll.save()
        return poll.checks[0]

    first = save(0, b'{"v":1}')
    same = save(1, b'{"v":1}')
    broken = save(2, None)
    next_version = save(4, b'{"v":2}')
    rollback = save(5, b'{"v":1}')
    assert (
        first["first_seen_utc"]
        == same["first_seen_utc"]
        == rollback["first_seen_utc"]
        == day.isoformat()
    )
    assert same["status"] == "same" and broken["status"] == "failed"
    assert (
        next_version["status"] == "changed"
        and next_version["previous_success_utc"] == same["seen_utc"]
    )
    assert not ew.known(tmp_path, day - dt.timedelta(seconds=1))
    assert (
        ew.known(tmp_path, day + dt.timedelta(days=3))["a"]["object"] == first["object"]
    )
    assert (
        ew.known(tmp_path, day + dt.timedelta(days=4))["a"]["object"]
        == next_version["object"]
    )
    with pytest.raises(ValueError, match="timezone"):
        ew.known(tmp_path, day.replace(tzinfo=None))
    assert len(ew.availability(tmp_path)) == 5
    (tmp_path / "objects" / (first["object"] + ".json.gz")).write_bytes(b"corrupt")
    with pytest.raises(OSError):
        ew.read_object(tmp_path, first["object"])


def test_no_data_is_not_zero_and_earlier_key_format_supported():
    at = dt.datetime(2024, 5, 5, 15, tzinfo=water.IST)
    system = "MID PENNAR RESERVOIR"

    def parse(splits, stamp=at):
        data = {
            "major": [
                {
                    "locationName": system,
                    "reservoirDataMap": {
                        "current": {
                            "eventGenTs": int(stamp.timestamp() * 1000),
                            "splitsDataMap": splits,
                        }
                    },
                }
            ],
            "medium": [],
        }
        return water.ap_outlets(json.dumps(data).encode(), at.date(), at)

    for key in ["North Canal", system + "-North Canal"]:
        north, south = parse({key: 0})
        assert north["actual_cusecs"] == 0 and south["actual_cusecs"] is None
    assert (
        parse({"North Canal": 3, system + "-North Canal": 0})[0]["actual_cusecs"]
        is None
    )
    assert parse({"North Canal": -1})[0]["actual_cusecs"] is None
    for date in [at - dt.timedelta(days=2), at + dt.timedelta(seconds=60)]:
        held = parse({"North Canal": 3}, date)[0]
        assert held["actual_cusecs"] is None and held["status"] == "date_held"


def test_no_meter_inference_or_pdf_success_from_link():
    assert water.quarter("Period From January 2026 To March 2026") == "2026-03"
    with pytest.raises(ValueError):
        water.quarter("From January 2026 To June 2026")
    with pytest.raises(ValueError):
        ew.pdf_report(b"<html>not available</html>", None)
    urls = [
        "https://www.apspdcl.in/files/new/Free%20Agl%20Sales%20July-2026.pdf",
        "https://www.apspdcl.in/files/new/Free%20Agl%20Sales%20May-2026.pdf",
    ]
    assert ew.newest_pdf(urls) == [urls[0]]
    x = water.reports(
        "https://www.apspdcl.in/AGLAssessedSales.php",
        b'<a href="https://other.example/agl.pdf"></a><a href="/agl.pdf"></a>',
        r"agl\.pdf$",
    )
    assert x == ["https://www.apspdcl.in/agl.pdf"]


def test_catalogue_never_confuses_assam_and_ap():
    row = {
        "id": "a",
        "url": "https://nwdp.nwic.gov.in/a/gwl_tel_6_hourly_cgwb_ap_2026_2030.csv",
    }
    bad = {
        "id": "b",
        "url": "https://nwdp.nwic.gov.in/a/gwl_tel_6_hourly_assam_as_2026_2030.csv",
    }
    a = json.dumps({"success": True, "result": {"resources": [row, bad]}}).encode()
    assert [x["id"] for x in ew.catalogue(a, "cg-telemetry")] == ["a"]
    h = b"Station,Agency,State,Latitude,Longitude,Data Acquisition Time,Groundwater Level Quarterly Manual (meter)\n"
    assert ew.records(h, "cg-manual")["held"] == "header_only"
    with pytest.raises(ValueError, match="Wrong network"):
        ew.records(h + b"X,CGWB,Assam,11,11,01-01-2026 00:00,1\n", "cg-manual")


def test_same_name_or_one_matching_day_is_not_enough():
    tele = pd.DataFrame(
        [{"label": "Well", "lat": 15.0, "lon": 78.0, "deepest_m": 30.5}]
    )
    reg = pd.DataFrame(
        [
            {
                "station_code": "K",
                "station_name": "Well",
                "lat": 15.0,
                "lon": 78.0,
                "depth_m": 62,
            }
        ]
    )
    values = pd.DataFrame([{"station_code": "K", "test_days": 4, "max_gap_m": 0.006}])

    def pick(a=tele, b=reg, c=values):
        return wells.reconcile(a, b, c).iloc[0]

    assert pick().supported_depth_m == 62
    assert pick(b=reg.assign(lat=15.1)).decision == "unmatched"
    assert pick(b=reg.assign(station_name="Well-2")).decision == "unmatched"
    assert pick(c=values.assign(test_days=1)).decision == "too_few_days"
    assert pick(c=values.assign(max_gap_m=0.12)).decision == "readings_disagree"
    assert pick(b=reg.assign(depth_m=22)).decision == "below_bottom"
    assert pd.isna(
        pick(b=pd.concat([reg, reg.assign(station_code="Z")])).supported_depth_m
    )


def test_hold_one_bottom_conflict_even_with_plausible_median():
    linked = pd.DataFrame(
        [
            {
                "label": "Well",
                "lat": 15.0,
                "lon": 78.0,
                "depth_m": 35.0,
                "station_code": "A",
                "decision": "supported",
                "supported_depth_m": 35.0,
            }
        ]
    )
    readings = pd.DataFrame(
        {
            "label": "Well",
            "lat": 15.0,
            "lon": 78.0,
            "time": pd.date_range("2026-05-01", periods=6, freq="6h"),
            "raw": [-22.0, -23.0, -24.0, -42.0, -999.0, 1.0],
        }
    )
    screened, conflicts = wells.subdaily_screen(linked, readings)
    row = screened.iloc[0]
    assert row.decision == "subdaily_conflict" and pd.isna(row.supported_depth_m)
    assert row.readings == 4 and row.conflicting_daily_medians == 0
    assert conflicts.excess_m.tolist() == [7.0]
    other = readings.iloc[[3]].assign(raw=-21.0)
    screened, conflicts = wells.subdaily_screen(linked, pd.concat([readings, other]))
    assert screened.iloc[0].readings == 3 and screened.iloc[0].supported_depth_m == 35.0
    assert conflicts.empty
    with pytest.raises(ValueError, match="Missing subdaily"):
        wells.subdaily_screen(linked, readings.assign(label="Other"))


def test_reviewed_output_coverage_and_quarantines():
    z = pd.read_csv(FOLDER / "mandal_coverage.csv")
    assert len(z) == z.mandal_id.nunique() == 670
    assert z.mapped_rock.eq(z.rock_share >= 0.5).all()
    assert (
        z.loc[z.assessment_check != "single unit", "annual_irrigation_estimate_ham"]
        .isna()
        .all()
    )
    t = pd.read_csv(FOLDER / "cg_links.csv")
    ok = t[t.decision == "supported"]
    assert len(ok) == 132 == ok.station_code.nunique()
    assert ok.test_days.min() >= 2 and ok.max_gap_m.max() <= 0.01
    assert ok.deepest_m.le(ok.supported_depth_m).all()
    assert ok.deepest_reading_m.le(ok.supported_depth_m).all()
    assert t.readings.sum() == 570287
    held = t[t.decision == "subdaily_conflict"]
    assert len(held) == 2 and held.conflicting_readings.sum() == 19
    conflicts = pd.read_csv(FOLDER / "bottom_conflicts.csv")
    assert len(conflicts) == 19 and set(conflicts.station_code) == set(
        held.station_code
    )
    assert conflicts.water_m.gt(conflicts.depth_m).all()
    assert t[t.decision != "supported"].supported_depth_m.isna().all()
    assert z[z.mapped_rock].cg_matched_locations.sum() == 99
    f = pd.read_csv(FOLDER / "original_33.csv")
    assert (
        len(f) == 33 and f.supported.sum() == 14 and f.supported.eq(f.sites).sum() == 12
    )
    a = pd.read_csv(FOLDER / "ap_outlets.csv")
    assert a.actual_cusecs.notna().sum() == 1060
    assert a.query('status!="reported"').actual_cusecs.isna().all()
    assert (
        a.loc[a.actual_cusecs.notna(), "observed_ist"]
        .str[:10]
        .eq(a.loc[a.actual_cusecs.notna(), "date"])
        .all()
    )
    p = pd.read_csv(FOLDER / "utility_quarters.csv")
    accepted = p[p.status == "accepted"]
    assert (
        accepted.quarter_end.nunique() == len(accepted) == 12
        and accepted.feeders.sum() == 46143
    )
    assert (
        accepted.metered_ag_mu + accepted.unmetered_ag_mu - accepted.billed_ag_mu
    ).abs().max() < 0.001
    assert (
        pd.read_csv(FOLDER / "board_annual.csv").iloc[-1].partial_through
        == "14.10.2025"
    )


def test_watch_history_integrity():
    for record in ew.history(ew.STORE):
        if record["status"] == "failed":
            continue
        assert record["seen_utc"] >= record["first_seen_utc"]
        assert ew.read_object(ew.STORE, record["object"])


def test_link_discovery_is_not_document_or_measurement_availability(tmp_path):
    first = dt.datetime(2026, 5, 28, tzinfo=dt.UTC)
    for i, items in enumerate([["a"], ["a", "b"], ["b"]]):
        when = first + dt.timedelta(days=2 * i)

        def reader(url, data, items=items, when=when):
            return json.dumps(items).encode(), when, None

        poll = ew.Poll(tmp_path, reader)
        poll.check("index/utility", "example", lambda b, t: json.loads(b))
        poll.check("cg-manual/header", "example", lambda b, t: {"held": "header_only"})
        poll.save()
    x = ew.releases(tmp_path)
    assert x.kind.tolist() == ["link_only", "link_only"]
    assert pd.isna(x.iloc[0].previous_success_utc)
    exported = list(csv.DictReader(x.to_csv(index=False).splitlines()))
    assert exported[0]["previous_success_utc"] == ""
    assert exported[1]["previous_success_utc"] == first.isoformat()
    assert x.iloc[1].previous_success_utc == first.isoformat()
    assert x.iloc[1].first_seen_utc == (first + dt.timedelta(days=2)).isoformat()
