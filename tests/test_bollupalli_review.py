"""Research-only checks for sensor echoes, missing releases and feeder identity."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import evidence_monitor as m
import evidence_watch as w
import pump_bollupalli as b
import pump_feeder_review as p


def data(name):
    return pd.read_csv(m.ROOT / (name + ".csv"))


def record(rows):
    return {"status": "observed", "readings": rows}


def test_archived_observations_and_sensitivity():
    s = data("slots").set_index("stamp").depth_m
    s.index = pd.to_datetime(s.index)
    assert s.index.is_unique
    observed = s.loc["2026-05":"2026-11"]
    assert observed.size == 827 and observed.nunique() == 698
    assert observed.resample("D").median().count() == 212
    c = b.compare(s)
    pd.testing.assert_frame_equal(c, data("sensitivity"))
    assert c.iloc[0].decline_m == pytest.approx(25.285)
    assert c.decline_m.min() > 24
    assert c.iloc[-2].decline_m < c.iloc[0].decline_m < c.iloc[-1].decline_m
    assert observed.loc["2026-05"].max() < observed.loc["2026-11"].min()
    assert observed.diff().abs().max() < 3


def test_keep_independent_readings_separate():
    x = data("witnesses").set_index("label")
    assert x.loc["Arthaveedu-GW", "change_m"] == 1.58
    assert x.loc["China Kandukuru_gw", "change_m"] == 8.13
    assert x.loc[x.status.ne("usable"), "change_m"].isna().all()
    g = data("rainfall")
    for name, n in [("POWER", 13), ("CHIRPS", 46)]:
        z = g[g["product"].eq(name)]
        assert len(z) == n and z.nsmallest(1, "mm").year.iloc[0] == 2026


def test_near_limit_spikes_occur_later():
    x = data("slots")
    hits = x[x.depth_m.between(48.9, 49.3)]
    assert len(hits) == 4 and hits.stamp.str.startswith("2026-12").all()
    assert hits.stamp.str.endswith("18:00:00").all()
    raw = [[r.stamp[:16], -r.depth_m] for r in x.itertuples()]
    check = m.logger_check(record(raw), "2026-12-28T08:00:00Z")
    assert check["near_limit_count"] == 4 and check["status"] == "review"
    assert not check["manual_confirmation"]


def test_station_and_units_checked_even_when_name_almost_same():
    hdr = "Station,State,Agency,Latitude,Longitude,Data Acquisition Time,Groundwater Level Telemetry 6 Hourly (meter)\n"
    first = "Bollupalli,Andhra Pradesh,CGWB,15.7042,78.9333,02-01-2027 00:00,-2\n"
    second = "Bollupalli_1,Andhra Pradesh,CGWB,15.7037,78.9343,02-01-2027 00:00,-38\n"

    def sample(text):
        return w.records(text.encode(), "cg-telemetry")["bollupalli"]

    assert sample(hdr + first + second)["readings"] == [["2027-01-02 00:00", -38]]
    assert sample(hdr + first)["status"] == "absent"
    assert (
        sample(hdr + second.replace("15.7037", "15.7060"))["status"]
        == "identity_review"
    )
    assert sample(hdr.replace("meter", "feet") + second)["status"] == "unit_review"


def test_clock_hold_stale_flat_missing_and_failed_poll():
    when = "2027-01-21T12:00:00Z"
    rows = [
        [f"2027-01-{i:02d} {h:02d}:00", -9]
        for i in range(1, 15)
        for h in (0, 6, 12, 18)
    ]
    assert (
        m.logger_check(record(rows + rows[:1]), when)["status"]
        == "clock_or_duplicate_review"
    )
    assert (
        m.logger_check(record(rows), "2026-12-31T00:00:00Z")["status"]
        == "clock_or_duplicate_review"
    )
    assert set(m.logger_check(record(rows[:12]), when)["flags"]) == {
        "stale",
        "eight_identical",
        "sparse",
    }
    item = {
        "status": "failed",
        "key": "cg-telemetry/file",
        "url": "https://nwdp.nwic.gov.in/gwl_tel_6_hourly_cgwb_ap_2026_2030.csv",
    }
    f = m.followup([item], lambda k: pytest.fail("used old release"))
    assert f["logger"]["status"] == "failed" and f["manual"]["status"] == "unavailable"
    assert m.followup([], None)["logger"]["status"] == "unavailable"


def test_manual_is_review_only_no_nearest_slot():
    a = ["2027-05-15 06:00", 44]
    out = m.manual_check(record([a]), record([[a[0], -45.25]]))
    assert out["status"] == "review_visit" and out["visits"][0]["difference_m"] == 1.25
    for values in [[], [["2027-05-15 00:00", -45.25]], [[a[0], -44]] * 2, [[a[0], 1]]]:
        assert (
            m.manual_check(record([a]), record(values))["visits"][0]["difference_m"]
            is None
        )


def test_circuits_are_unique_unchanged_and_indivisible():
    ids = data("circuit_ids")
    assert ids.code.nunique() == len(ids) == 26
    x = data("quarterly_inputs")
    assert len(x) == 260 and x.groupby("code").quarter.nunique().eq(10).all()
    assert not x.duplicated(["quarter", "serial"]).any()
    assert x.input_mu.gt(0).all() and x.section.nunique() == 7
    key = ids[ids.section == "GUDUR"].iloc[0]
    r = {
        "feeder_code": str(key.code),
        "station_name": key.pair.split("|")[0],
        "feeder_name": key.pair.split("|")[1],
        "serial": 1,
        "subdivision": "GUDUR_KNL",
        "circle": "KURNOOL",
        "received_mu": 0.2,
    }
    assert m.power_check({"circuits": m.circuits([r])})["GUDUR"]["input_mu"] is None
    records = m.circuits([r], ids[ids.code.eq(key.code)])
    assert records[0]["input_mu"] == 0.2
    for k, v in [("feeder_name", "other"), ("circle", "NELLORE"), ("received_mu", 0)]:
        assert (
            m.circuits([{**r, k: v}], ids[ids.code.eq(key.code)])[0]["input_mu"] is None
        )
    with pytest.raises(ValueError):
        m.circuits([r, r])


def test_no_laundering_of_account_mismatches(tmp_path, monkeypatch):
    old = p.ROOT
    for name in ["circuit_ids", "south_scans", "quarterly_inputs", "south_spot_checks"]:
        path = old / (name + ".csv")
        (tmp_path / path.name).write_bytes(path.read_bytes())
    monkeypatch.setattr(p, "ROOT", tmp_path)
    p.south()
    for name in ["spot_holds", "south_months", "input_comparison"]:
        pd.testing.assert_frame_equal(
            pd.read_csv(tmp_path / (name + ".csv")), data(name)
        )
    c = data("input_comparison")
    assert len(c) == 16 and c.within_rounding.sum() == 6
    assert data("spot_holds").exceeds_quarter.sum() == 3
    assert data("south_months").section.value_counts().to_dict() == {
        "DHONE": 8,
        "YEMMIGANUR": 7,
        "GUDUR": 7,
        "GOOTY": 6,
    }


def test_central_account_reconciliation():
    z = data("central_legacy")
    assert len(z) == 240 and z.groupby("code").month.nunique().eq(12).all()
    assert (
        z.feeder_kwh * 0.938 - z.other_kwh.fillna(0) - z.assessed_ag_kwh
    ).abs().max() <= 1
    one = "JAN-25 KWH\n 303451140201 176400 0 6.2 165463"
    ids = {"303451140201": 349}
    assert p.legacy(one, "2025-01", ids)[0]["assessed_ag_kwh"] == 165463
    for bad in [one + one, one.replace("JAN", "MAY"), one.replace("165463", "155463")]:
        with pytest.raises(ValueError):
            p.legacy(bad, "2025-01", ids)
    sample = data("central_months")
    assert sample.groupby("boundary").size().to_dict() == {341: 10, 349: 9}
    assert "2025-12" not in set(sample[sample.boundary.eq(349)].month)


def test_two_stations_by_name_and_location():
    header = ("Station,State,Agency,Latitude,Longitude,Data Acquisition Time,"
              "Groundwater Level Telemetry 6 Hourly (meter)\n")
    s = "Yerrabalem_1,Andhra Pradesh,CGWB,15.5606,79.0154,01-01-2027 00:00,-49\n"
    obj = w.records((header + s).encode(), "cg-telemetry")
    assert obj["bollupalli"]["status"] == "absent"
    assert obj["yerrabalem"]["readings"] == [["2027-01-01 00:00", -49]]
    for bad in (s.replace("_1", ""), s.replace("79.0154", "79.1054")):
        hold = w.records((header + bad).encode(), "cg-telemetry")
        assert hold["yerrabalem"]["status"] == "identity_review"


def slots(values):
    t = pd.date_range("2027-01-01", periods=len(values), freq="6h")
    return record([[str(at)[:16], -v] for at, v in zip(t, values) if v is not None])


def test_echo_vs_sustained_spells_and_gaps():
    now = "2027-01-06T12:00:00Z"
    echo = m.logger_check(slots([45, 49, 46, 49, 48]), now)
    assert echo["band_detail"]["isolated_peaks"] == 2
    assert echo["band_detail"]["following_slots"] == "pending"
    obs = [49, 49.07] * 4
    sustained = m.logger_check(slots(obs), now)
    assert "sustained_near_49m" in sustained["flags"]
    assert sustained["band_detail"]["current_run_slots"] == 8
    gapped = m.logger_check(slots(obs[:4] + [None] + obs[4:]), now)
    assert gapped["band_detail"]["longest_run_slots"] == 4
    assert "sustained_near_49m" not in gapped["flags"]
    for tail, label in [
        ([48] * 4, "four_shallower"),
        ([51] * 4, "four_deeper"),
        ([51, 48, 48, 48], "mixed"),
        ([48, None, 48, 48], "interrupted"),
        ([48, 0, 48, 48], "interrupted"),
    ]:
        out = m.logger_check(slots(obs + tail), now)
        assert out["band_detail"]["following_slots"] == label
        assert out["status"] == "review" and not out["manual_confirmation"]


def test_manual_review_stays_at_same_well_and_edition():
    item = {"status": "same", "seen_utc": "2027-01-03T12:00:00Z", "object": "t",
            "key": "cg-telemetry/file", "url": "gwl_tel_6_hourly_cgwb_ap_2026_2030.csv"}
    man = dict(item, object="m", key="cg-manual/file", url="gwl_manual_quarterly_cgwb_ap_2026_2030.csv")
    pool = {"t": {"bollupalli": slots([35]), "yerrabalem": slots([49])},
            "m": {"yerrabalem": record([["2027-01-01 00:00", 48.5]])}}
    out = m.followup([item, man], pool.get)
    assert out["manual"]["status"] == "unavailable"
    assert out["yerrabalem"]["manual"]["visits"][0]["difference_m"] == 0.5
    for records, expected in [([item, item], "ambiguous_edition"),
                              ([dict(item, status="failed")], "failed")]:
        out = m.followup(records, pool.get)
        assert out["logger"]["status"] == out["yerrabalem"]["logger"]["status"] == expected
    del pool["t"]["yerrabalem"]
    assert m.followup([item], pool.get)["yerrabalem"]["logger"]["status"] == "unavailable"
