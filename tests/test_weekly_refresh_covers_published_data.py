"""Every file the site reads must survive the weekly refresh.

Two separate refreshes have already served stale data because a file the UI
imports was rebuilt by the pipeline and then not committed: the workflow's
`git add` list is written by hand, and adding a data file to the app is done in
a different file by a different change. This test ties the two together.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_TS = os.path.join(ROOT, "app", "lib", "data.ts")
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "phase3_weekly_levels.yml")
# Every directory the site's source lives in. Data files are not only imported
# by data.ts: a large file belongs in its own module so client bundles do not
# carry it, and a component may read its own file.
SOURCE_DIRS = [os.path.join(ROOT, "app", name) for name in ("lib", "components", "app")]

# Files the pipeline deliberately never regenerates. Each needs a reason, because
# "it is static" is exactly what was believed about the files that went stale.
STATIC_BY_DESIGN = {
    "ap_map_display.json": (
        "the outlines the maps draw: official outlines rebuilt from a signed-in data lake pull "
        "(phase3_levels/fetch_datalake.py, then build_official_boundaries.py --publish) over the "
        "prototype polygons; the weekly job has no data lake credentials, so it is run deliberately"
    ),
    "gw_state_snapshot.json": (
        "the State network's latest well readings, from the same signed-in data lake pull "
        "(build_datalake_snapshot.py); dated in the file and refreshed when the pull is re-run"
    ),
    "gw_state_summary.json": "the statewide digest of gw_state_snapshot.json, written with it",
    "ap_district_geometry.json": "district polygons and their layer ranges",
    "ap_label_area.json": (
        "the outline the basemap names places within, built by scripts/build_label_area.py from "
        "ap_district_geometry.json; tests/test_label_area.py fails if it no longer covers the districts"
    ),
    "dashboard_summary.json": "a July 2026 snapshot; the UI derives its live figures in data.ts instead",
    "mandal_moved_ids.json": (
        "old page addresses of the 20 mandals refiled to their right district in Nov 2026 "
        "(fix_misfiled_districts.py); a record of a one-time change, so links already sent keep working"
    ),
    "cyclone_clouds.json": (
        "the hourly Himawari-9 cloud film of Cyclones Arnab and Murasu (25 Oct to 6 Nov 2026), built "
        "once by phase3_levels/build_cyclone_clouds.py; the storms are over and NASA GIBS keeps "
        "Himawari only for a limited window, so it is a record, not a feed"
    ),
    "grace_film.json": (
        "Andhra Pradesh's water from space, GRACE and GRACE-FO monthly mascons (CSR, University of Texas) beside the "
        "APWRIMS wells; built by phase3_levels/build_grace_film.py when CSR posts a month, two to three months late, "
        "so it is run by hand monthly rather than weekly"
    ),
    "cyclone_tanks.json": (
        "village tank water before Cyclone Arnab and after Cyclone Murasu (Oct and Nov 2026), from Sentinel-2, with "
        "two before-and-after pictures; built once by phase3_levels/build_cyclone_tanks.py after the storms"
    ),
    "rain_film.json": (
        "the 2026 season's rain from space, NASA IMERG daily from 1 June to 10 November, beside the State's gauge "
        "total; built once by phase3_levels/build_rain_film.py when the season closed"
    ),
    "live_clouds.json": (
        "the last 48 hours of Himawari-9 over the Bay, rebuilt by phase3_levels/build_live_clouds.py in the cyclone "
        "page's morning job and the sensors' evening job while a storm is near; between storms it stands as the last one left it"
    ),
    "nwdp_context.json": "Pinned NWDP well and CWC map editions rebuilt with build_nwdp.py on source changes",
    "nwdp_detail.json": "The same NWDP snapshot, local monthly medians and diagrams only",
    "nwdp_check.json": "Repeat-site comparison rebuilt by validate_nwdp.py with the frozen historical trial",
    "source_readiness.json": "hand-maintained description of which sources are live",
    "water_quality.json": (
        "habitations the Jal Jeevan Mission marks as quality affected; the public report encrypts its query, "
        "so it is read through the page into phase3_levels/data/jjm_quality_affected_habitations.csv and "
        "rebuilt by phase3_levels/build_water_quality.py by hand; the list changes slowly and is dated in the file"
    ),
    "ap_temperature.json": (
        "the long temperature record; built by phase3_levels/build_temperature_record.py "
        "from 250 MB of sources that gain a month at a time, so it refreshes monthly "
        "alongside the Pacific panel rather than weekly"
    ),
    "cross_network_check.json": (
        "the forecast checked on CGWB's wells; built by phase3_levels/validate_cross_network.py "
        "from the git-ignored rolling backtest rows and CGWB readings that end in August 2023, so "
        "it is re-run by hand whenever the backtest is"
    ),
    "enso_pacific.json": (
        "the Pacific panel's month frames; built by phase3_levels/build_enso_pacific.py "
        "from a 159 MB source that gains one month at a time, so it is run deliberately "
        "rather than weekly, like the boundary alias table"
    ),
    "crop_water_record.json": (
        "the crop water check's track record over past kharif seasons; built by hand with "
        "phase3_levels/build_crop_water_record.py when a season ends (about an hour of paced "
        "ERA5 downloads, cached), and dated in the file"
    ),
    "village_offsets_summary.json": (
        "the dozen figures the /districts card needs, written beside village_offsets.json "
        "by the same hand-run builder and static for the same reason: the CGWB well records "
        "it rests on end in 2023 and the offsets are persistent"
    ),
    "village_offsets.json": (
        "each village's fixed offset from its mandal, built by "
        "phase3_levels/build_village_offsets.py from CGWB's quality-controlled well "
        "records, which are git-ignored for size and end in 2023; the offsets are "
        "~94% persistent, which is the finding the file exists to carry, so they do "
        "not go stale on a weekly cadence -- re-run when newer well records arrive"
    ),
    "monsoon_film.json": (
        "the narrated film's chapters and the figures it speaks; a fixed edition, rebuilt "
        "only when the film is re-narrated and re-rendered (scripts/prepare_monsoon_film.py), "
        "and the Monsoon page names any live figure that has moved since"
    ),
}


def imported_data_files():
    found = set()
    for base in SOURCE_DIRS:
        for folder, _, names in os.walk(base):
            for name in names:
                if name.endswith((".ts", ".tsx")):
                    source = open(os.path.join(folder, name)).read()
                    found |= set(re.findall(r'from "(?:\.\./)+data/([A-Za-z0-9_]+\.json)"', source))
    return found


def committed_data_files():
    workflow = open(WORKFLOW).read()
    block = workflow[workflow.index("git add"):workflow.index("git commit")]
    return set(re.findall(r"app/data/([A-Za-z0-9_]+\.json)", block))


def fetched_public_payloads():
    """Files under app/public that a component fetches at runtime.

    These never appear in data.ts, so the import check below cannot see them. The
    depth time-lapse was rebuilt by the weekly pipeline and left uncommitted, which
    would have frozen it at the day it shipped while every figure beside it moved.
    """
    found = set()
    for folder, _, names in os.walk(os.path.join(ROOT, "app", "components")):
        if "node_modules" in folder:
            continue
        for name in names:
            if not name.endswith((".ts", ".tsx")):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                found |= set(re.findall(r"fetch\(`\$\{BASE\}(/geo/[A-Za-z0-9_.-]+\.json)`", handle.read()))
    return found


def test_every_public_payload_a_component_fetches_is_committed():
    workflow = open(WORKFLOW).read()
    block = workflow[workflow.index("git add"):workflow.index("git commit")]
    missing = set()
    for path in fetched_public_payloads():
        # A payload with a route handler is rebuilt by every export, so it cannot
        # go stale and is never committed.
        if os.path.isdir(os.path.join(ROOT, "app", "app", path.lstrip("/"))):
            continue
        if f"app/public{path}" not in block:
            missing.add(path)
    assert not missing, (
        "a component fetches these at runtime and the weekly refresh does not commit them, "
        f"so a rebuild would be discarded: {sorted(missing)}"
    )


def test_every_imported_data_file_is_committed_or_declared_static():
    missing = imported_data_files() - committed_data_files() - set(STATIC_BY_DESIGN)
    assert not missing, (
        "app/lib/data.ts imports these, but the weekly refresh neither commits them nor "
        f"declares them static, so a rebuild would be discarded: {sorted(missing)}"
    )


def test_the_static_list_does_not_grow_stale_claims():
    """A file named static must still be imported; otherwise the reason is dead."""
    unused = set(STATIC_BY_DESIGN) - imported_data_files()
    assert not unused, f"declared static but no longer imported: {sorted(unused)}"


def test_the_monsoon_watch_is_both_built_and_committed():
    weekly = open(os.path.join(ROOT, "phase3_levels", "fetch_weekly.py")).read()
    assert "build_monsoon_watch.py" in weekly
    assert "fetch_enso_index.py" in weekly
    assert "monsoon_watch.json" in committed_data_files()


def test_the_water_context_is_both_fetched_and_committed():
    weekly = open(os.path.join(ROOT, "phase3_levels", "fetch_weekly.py")).read()
    assert "fetch_apwrims_context.py" in weekly
    for name in ("water_context.json", "water_context_summary.json", "water_context_mandals.json"):
        assert name in committed_data_files()
        assert name in imported_data_files()


def test_the_drought_watch_is_both_built_and_committed():
    weekly = open(os.path.join(ROOT, "phase3_levels", "fetch_weekly.py")).read()
    assert "build_drought_watch.py" in weekly
    for name in ("drought_watch.json", "drought_watch_summary.json"):
        assert name in committed_data_files()
        assert name in imported_data_files()


def test_the_full_drought_watch_stays_out_of_client_components():
    """Every mandal's indicators and weekly series: the Drought Watch page and mandal
    pages render it on the server; client code gets the summary."""
    offenders = []
    for base in SOURCE_DIRS:
        for folder, _, names in os.walk(base):
            for name in names:
                if not name.endswith((".ts", ".tsx")):
                    continue
                source = open(os.path.join(folder, name)).read()
                client = source.lstrip().startswith(('"use client"', "'use client'"))
                if client and ("lib/droughtWatch" in source or "drought_watch.json" in source or "MandalDroughtCheck" in source):
                    offenders.append(os.path.relpath(os.path.join(folder, name), ROOT))
    assert not offenders, f"client components import the full drought watch: {offenders}"


def test_the_state_snapshot_stays_out_of_client_components():
    """Every mandal's State reading is rendered on the server; client code gets none of it."""
    offenders = []
    for base in SOURCE_DIRS:
        for folder, _, names in os.walk(base):
            for name in names:
                if not name.endswith((".ts", ".tsx")):
                    continue
                source = open(os.path.join(folder, name)).read()
                client = source.lstrip().startswith(('"use client"', "'use client'"))
                if client and ("lib/stateSnapshot" in source or "gw_state_snapshot.json" in source or "MandalStateReading" in source):
                    offenders.append(os.path.relpath(os.path.join(folder, name), ROOT))
    assert not offenders, f"client components import the State snapshot: {offenders}"


def test_the_full_water_context_stays_out_of_client_components():
    """At half a megabyte it would ride along to every visitor of a client page."""
    offenders = []
    for base in SOURCE_DIRS:
        for folder, _, names in os.walk(base):
            for name in names:
                if not name.endswith((".ts", ".tsx")):
                    continue
                source = open(os.path.join(folder, name)).read()
                client = source.lstrip().startswith(('"use client"', "'use client'"))
                if client and ("lib/waterContext" in source or "water_context.json" in source):
                    offenders.append(os.path.relpath(os.path.join(folder, name), ROOT))
    data_ts = open(DATA_TS).read()
    assert "water_context" not in "".join(re.findall(r'^import .*$', data_ts, re.M)), \
        "data.ts reaches client bundles; it must not import the water-context files"
    assert not offenders, f"client components import the full water context: {offenders}"


def test_the_field_signals_are_both_fetched_and_committed():
    weekly = open(os.path.join(ROOT, "phase3_levels", "fetch_weekly.py")).read()
    assert "fetch_field_signals.py" in weekly
    for name in ("field_signals.json", "field_signals_mandals.json"):
        assert name in committed_data_files()
        assert name in imported_data_files()


def test_the_full_field_signals_stay_out_of_client_components():
    """Every mandal's forecast, weekly series and volumes (~400 KB): server code passes on
    what a page draws; client code gets the map layers in field_signals_mandals.json."""
    offenders = []
    for base in SOURCE_DIRS:
        for folder, _, names in os.walk(base):
            for name in names:
                if not name.endswith((".ts", ".tsx")):
                    continue
                source = open(os.path.join(folder, name)).read()
                client = source.lstrip().startswith(('"use client"', "'use client'"))
                if client and ("lib/fieldSignalsServer" in source or "field_signals.json" in source):
                    offenders.append(os.path.relpath(os.path.join(folder, name), ROOT))
    assert not offenders, f"client components import the full field signals: {offenders}"
