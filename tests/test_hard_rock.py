"""No public dataset cache or downloads required for these checks."""

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
# The weekly runner loads these scripts as top-level modules from phase3_levels.
sys.path.insert(0, str(ROOT / "phase3_levels"))
import build_rock_monitor as monitor  # noqa: E402
import cgwb_seasonal as seasonal  # noqa: E402
import decline_review as review  # noqa: E402
import hard_rock_network as network  # noqa: E402
import hard_rock_trial as rock  # noqa: E402


def report(name):
    return json.loads((ROOT / "reports" / (name + ".json")).read_bytes())


def test_neighbours_and_normals_never_use_current_or_future_outcomes():
    rows = []
    for i in range(6):
        for year in range(2016, 2022):
            rows.append(
                dict(
                    mkey=str(i),
                    date=f"{year}-05",
                    target_date=f"{year}-08",
                    cur=10.0 + i,
                    target=year - 2005.0 + i,
                    delta1=i * 0.1,
                    delta3=i * 0.2,
                    rain_12m=310.0,
                    rainDeviation=i,
                    lat=14.0 + i / 10,
                    lon=78.0,
                    aquifer_type="hard_rock",
                )
            )
    d = pd.DataFrame(rows)
    predicted = rock.features(d)
    d.loc[d.date >= "2020-05", "target"] = 9999.0
    changed = rock.features(d)
    keep = predicted.date <= "2020-05"
    pd.testing.assert_frame_equal(predicted.loc[keep, rock.EXTRA], changed.loc[keep, rock.EXTRA])
    assert predicted.loc[predicted.date == "2020-05", "fallRate"].eq(0.75).all()
    assert predicted.peerMove.notna().all()
    with pytest.raises(ValueError):
        rock.features(pd.concat([d, d.iloc[:1]]))
    with pytest.raises(ValueError):
        rock.fit(d, d)


def test_preseason_ranking_ignores_unavailable_observations():
    data = pd.DataFrame(
        dict(mkey=["a", "b"], boundary=[1, 2], year=2023, window="may_aug", cur=6.0, raw=[0.4, 0.6])
    )
    may = pd.DataFrame(dict(boundary=[1, 2], year=2023, mayBore=[True, False]))
    history = pd.DataFrame(
        dict(mandal_uuid=["a", "a", "a"], date=["2023-06", "2023-07", "2023-08"], level_mbgl=[7, 8, 25])
    )
    given = review.add_evidence(data, may, history)
    assert given.june.tolist() == [1, 0.6] and given.july.tolist() == [2, 0.6]
    assert given.julyKnown.tolist() == [True, False]
    assert given.boreFirst.idxmax() == 0
    history.loc[history.date == "2023-08", "level_mbgl"] = 2
    pd.testing.assert_frame_equal(given, review.add_evidence(data, may, history))


def test_queue_is_deterministic_with_fixed_capacity():
    x = pd.DataFrame(
        dict(
            mkey=["a", "b", "c", "d"],
            target_date=["2023-08"] * 2 + ["2024-08"] * 2,
            rank=[1, 1, 2, 3],
            event=[True, True, True, False],
        )
    )
    keep = rock.selected(x, "rank", 0.1)
    assert keep.tolist() == [True, False, False, True]
    assert rock.counts(keep, x.event) == dict(
        selected=2, hits=1, missed=2, falseAlarms=1, precision=0.5, recall=0.3333
    )
    with pytest.raises(ValueError):
        rock.selected(pd.concat([x, x]), "rank", 0.1)


def test_station_history_stays_frozen_for_later_years():
    x = pd.DataFrame(
        dict(
            year=range(2017, 2026),
            station_code=1,
            window="jan_may",
            well_type="unreported",
            lat=15.0,
            lon=78.0,
            aquifer="hard_rock",
            start=8.0,
            end=range(9, 18),
        )
    )
    x["change"] = x.end - x.start
    a = network.site_history(x)
    x.loc[x.year > 2020, ["change", "end"]] = -200.0
    b = network.site_history(x)
    pd.testing.assert_frame_equal(a[network.SITE], b[network.SITE])
    assert a.iloc[-1].previousChange == 4 and a.iloc[-1].yearsSince == 5


def test_calendar_pairs_require_returning_locations_and_exact_months():
    rows = pd.DataFrame(
        dict(
            site=[1, 1, 2, 3, 3],
            year=2025,
            boundary=1,
            level=[1.0, 4.0, 3.0, 4.0, 8.0],
            date=pd.to_datetime(["2025-01-01", "2025-05-25", "2025-05-25", "2025-01-01", "2025-04-30"]),
        )
    )
    pairs = seasonal.pairs(rows)
    assert pairs.site.tolist() == [1] and pairs.change.tolist() == [3.0]
    with pytest.raises(pd.errors.MergeError):
        seasonal.pairs(pd.concat([rows, rows.iloc[:1]]))


def test_overlap_includes_five_centimetre_ties(monkeypatch, tmp_path):
    old = pd.DataFrame(dict(lat=[15.0], lon=[78.0], date=["2023-01-01"], level_mbgl=[1.20]))
    path = tmp_path / "manual.csv"
    old.to_csv(path, index=False)
    monkeypatch.setattr(seasonal.rc.cg, "CGWB", str(path))
    d = pd.DataFrame(dict(lat=[15.0], lon=[78.0], month=["2023-01"], year=2023, level=[1.25]))
    assert seasonal.overlap(d)["within5cm"] == 1
    assert not seasonal.overlap(d)["eligibleForLinkage"]


def test_prospective_rock_trials_reference_the_unchanged_shadow():
    report = json.loads(monitor.SCORE.read_bytes())
    calls = monitor.read(monitor.FOLDER, report["archives"])
    original = monitor.shadow.read_trials(monitor.shadow.ARCHIVE)
    assert len(calls) == report["n"] >= 238
    for (sid, target), row in calls.items():
        _, parent = original[monitor.shadow.VERSION, sid, target]
        assert row["parallel"] == parent["point"] and row["public"] == parent["published"]
        assert row["origin"] == parent["origin"] and row["publicVersion"] == parent["publishedModel"]


def test_score_never_treats_missing_as_no_change_and_checks_tampering(tmp_path):
    call = dict(
        series="s",
        origin="2026-11",
        target="2027-02",
        start=5.0,
        public=6.0,
        parallel=6.0,
        specialist=8.0,
        midpoint=7.0,
        riskScore=0.4,
        parallelReview=False,
        eventReview=True,
        publicIssue="2026-12-20",
    )
    data = dict(
        issued="2026-12-28",
        calls=[call],
        status="research_only",
        version=rock.VERSION,
        parallelVersion=monitor.shadow.VERSION,
    )
    path = tmp_path / "2026-12-28.json"
    path.write_text(json.dumps(data))
    calls = monitor.read(tmp_path, {})
    assert monitor.score(calls, {}, set())["overall"] == {"n": 0}
    readings = {"s": {"2027-02": 7.0}}
    assert monitor.score(calls, readings, {"s"})["held"] == {"2027-02": 1}
    score = monitor.score(calls, readings, set())["overall"]
    assert (
        score["falls"] == 1 and score["mae"]["midpoint"] == 0 and score["review"]["eventReview"]["hits"] == 1
    )
    with pytest.raises(ValueError):
        monitor.read(tmp_path, {path.name: "wrong"})
    data["calls"].append(call)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        monitor.read(tmp_path, {})


def test_research_reports_do_not_pool_networks_or_review_outcomes():
    state = report("hard_rock_trial")
    assert state["rolling"]["n"] == state["unseenDistricts"]["n"] == 8647
    new = report("cgwb_seasonal")
    assert new["status"] == "standalone_only" and not new["overlap"]["eligibleForLinkage"]
    main = report("hard_rock_network")
    assert main["original"]["all"]["falls2"] == 31 and main["original"]["all"]["n"] == 427
    assert set(main["janMay"]["year"]) == {"2024", "2025"}
    assert main["janMay"]["trainingThrough"] <= 2020 and main["janMay"]["all"]["n"] == 772
    for group in report("decline_review")["years"].values():
        for fraction in ("10", "20"):
            assert len({q["selected"] for q in group[fraction].values()}) == 1
            for q in group[fraction].values():
                assert q["hits"] + q["missed"] == group["events"]
                assert q["hits"] + q["falseAlarms"] == q["selected"]
    water = report("water_use_evidence")
    assert water["annual2025"]["districts"] == 26
    for row in water["grossAreaHa"].values():
        assert row["gross"] == sum(row[k] for k in ["canal", "tubewell", "tank", "lift", "dug", "other"])


def test_irrigation_uses_only_dated_unique_series():
    import irrigation_sensitivity as sensitivity

    data = pd.DataFrame(
        dict(
            date=["2022-03", "2022-04", "2022-04", "2022-04", "2022-04"],
            mkey=["1", "1", "2", "3", "4"],
            district=["Ananthapuramu"] * 4 + ["Other"],
            mandal=["A", "A", "B", "B", "C"],
        )
    )
    areas = pd.DataFrame(
        dict(
            year="2019-20",
            season="Annual",
            sourceDistrict="Ananthapuramu",
            mandal=["A", "B", "C"],
            canal=50,
            tubewell=50,
            dug=0,
            gross=100,
        )
    )
    eligible = sensitivity.align(data, areas)
    assert eligible.mkey.tolist() == ["1"] and eligible.date.tolist() == ["2022-04"]
    assert eligible.wellShare.tolist() == [0.5]
    assert report("irrigation_sensitivity")["cases"] == 1117


def test_prospective_monitor_never_backfills_an_earlier_trial():
    pairs = {(monitor.shadow.VERSION, "x", "2027-02"): ("2026-12-28", dict(origin="2026-11"))}
    measured = {"x": {"2026-11": 1.0}}
    assert monitor.issue("2026-12-29", {}, pairs, measured, set()) == []
    assert monitor.issue("2026-12-28", {}, pairs, measured, {"x"}) == []
    assert monitor.issue("2026-12-28", {("x", "2027-02"): {}}, pairs, measured, set()) == []
