"""Keep the NWDP evidence separate from releases and forecasts."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase3_levels"))
import build_nwdp as nw
import validate_nwdp as check


def load(name):
    return json.loads((nw.APP / (name + ".json")).read_bytes())


def test_sources_pinned_and_rollup_reconciles(tmp_path):
    context = load("nwdp_context")
    assert context["sources"] == nw.SOURCES
    (tmp_path / "monthly.csv").write_text("incomplete")
    with pytest.raises(ValueError, match="Wrong NWDP"):
        nw.checked_file(tmp_path, "monthly.csv", False)
    assert context["geometrySha256"] == hashlib.sha256((nw.APP / "ap_map_geometry.json").read_bytes()).hexdigest()
    audit = context["archive"]
    assert audit["rows"] == sum(audit[k] for k in ("depthRejected", "copiedRows", "unmappedRows", "included"))
    assert 0 < audit["locations"] <= audit["includedIds"] <= audit["wellIds"]
    assert "2025-01" in audit["copiedMonths"]


def test_published_panels_and_coverage():
    data, ctx = load("nwdp_detail"), load("nwdp_context")
    rows = ctx["mandals"]
    assert set(data) == set(rows) == {i["identity"]["mandalId"] for i in load("mandal_groundwater_records_v2")["records"]}
    assert sum(bool(r["months"]) for r in rows.values()) == ctx["archive"]["mandals"]
    assert sum(r["canals"] for r in rows.values()) == ctx["irrigation"]["withCanals"]
    assert sum(r["commandPct"] > 0 for r in rows.values()) == ctx["irrigation"]["withCommand"]
    for key, d in data.items():
        entry = rows[key]
        assert set(d) == {"csv", "outline", "command", "network"}
        assert d["outline"].startswith("M") and bool(d["network"]) == entry["canals"]
        assert 0 <= entry["commandPct"] <= 100 and bool(d["command"]) == (entry["commandPct"] > 0)
        months = []
        for line in d["csv"].splitlines():
            month, depth, sites = line.split(",")
            assert 0 < float(depth) < 60 and int(sites) >= 1
            assert month not in ctx["archive"]["copiedMonths"]
            assert ctx["archive"]["first"] <= month <= ctx["archive"]["last"]
            months.append(month)
        assert months == sorted(set(months)) and len(months) == entry["months"]


def test_shared_boundaries_and_conflicting_blocks_are_withheld():
    sites = pd.DataFrame({"id": [1, 2, 3, 4], "Longitude": [0, 1, 1.5, 2.5], "Latitude": [1] * 4,
                          nw.BLOCK: ["A", "A", "B", "A"], "site": range(4)})
    matched = nw.unique_matches(sites, np.array([box(0, 0, 2, 2), box(1.2, 0, 3, 2)]), [{"A"}, {"B"}])
    assert matched.id.tolist() == [2]


def test_screen_depth_and_carried_forward():
    raw = pd.DataFrame({"Well ID": [1, 1, 2, 2, 3, 4], "Longitude": [1] * 6, "Latitude": [1] * 6,
                        "State Name (as per LGD)": ["Andhra Pradesh"] * 6, nw.BLOCK: ["A"] * 6,
                        "Date": ["01-04-2024", "01-05-2024"] * 3, "Well Depth, m": [10] * 6,
                        "Water Level": [2, 2, 3, 3, 11, 0]})
    clean, _, audit = nw.screen(raw)
    assert clean.depth.tolist() == [2, 3]
    assert audit["depthRejected"] == audit["copiedRows"] == 2
    with pytest.raises(ValueError, match="Duplicate"):
        nw.screen(pd.concat([raw, raw]))


def test_overlap_unions_projects_and_rejects_point_touches():
    area = box(0, 0, 10, 10)
    projects = np.array([box(0, 0, 6, 10), box(2, 0, 7, 10), box(10, 2, 12, 9)])
    assert nw.overlay(area, projects, shapely.STRtree(projects), 2).area == 70
    routes = np.array([LineString([(-1, -1), (0, 0)])])
    assert nw.overlay(area, routes, shapely.STRtree(routes), 1).is_empty


def test_site_roster_and_repeated_coordinates():
    df = pd.DataFrame({"id": [1, 2, 3, 4, 1, 2, 3, 5], "site": [0, 0, 1, 2, 0, 0, 1, 2],
                       "boundary": [0] * 8, "depth": [1, 3, 4, 8, 2, 6, 10, 40],
                       "month": ["2024-01"] * 4 + ["2024-04"] * 4})
    assert nw.monthly(df).depth.tolist() == [4, 10]
    change = check.site_changes(df)
    assert change.sites.tolist() == [2]
    assert change.move.tolist() == [4]  # median of (median of 1 and 3) and 6


def test_validation_uses_three_months_and_no_future_labels():
    df = pd.DataFrame(dict(date=["2025-05"], mkey=["x"], target_date=["2025-08"], lastTrainingTarget=["2025-06"]))
    with pytest.raises(ValueError, match="Invalid hindcast"):
        check.align(df, [], {})
    with pytest.raises(ValueError, match="Invalid hindcast"):
        check.align(df.assign(lastTrainingTarget="2025-04", target_date="2025-09"), [], {})
    result = load("nwdp_check")
    assert result["archiveSha256"] == nw.SOURCES["monthly.csv"]["sha256"]
    assert result["model"] == load("forecast_monitor")["trial"]["version"]
    strict = result["threeLocations"]
    assert 0 < strict["pairs"] <= result["all"]["pairs"]
    for split in ("byCommandOverlap", "bySeason"):
        assert sum(g["pairs"] for g in result[split].values()) == strict["pairs"]
