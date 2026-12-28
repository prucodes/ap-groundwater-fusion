"""Phase 3 — weekly hands-off pipeline.

Runs on a schedule (cron / GitHub Action). No manual week-by-week feeding:
it pulls the latest open satellite data, rebuilds the per-mandal features, and
re-predicts groundwater levels (metres) with the trained model.

Optional source fetch failures retain the previously validated local asset.
Required modelling, evaluation, publication and contract-validation failures stop
publication:
  1. Pull latest NASA GRACE-DA rasters
  2. Pull latest CHIRPS rainfall
  3. (Refresh TerraClimate balance — monthly cadence)
  4. Build holdout-safe nowcasts -> outputs/mandal_nowcasts_v2.json
  5. Rebuild structured evaluations, V2 records, model card and manifest
  6. Validate the active contract

Wire real fetchers by pointing STEPS at the project's scripts/ (some already
exist: fetch_chirps_rainfall.py, fetch_terraclimate_balance.py).
"""
import json, os, subprocess, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable


DEFAULT_STEP_TIMEOUT = 1800


def step(name, args, cwd=ROOT, required=False, timeout=DEFAULT_STEP_TIMEOUT, out=None):
    """Run one step. With `out`, its lines go there instead of straight to the log, so a lane
    running beside others prints as one block."""
    say = out.append if out is not None else print
    started = datetime.datetime.now()
    say(f"\n→ {name}")
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        ok = r.returncode == 0
        tail = (r.stdout or r.stderr).strip().splitlines()[-3:]
        for ln in tail:
            say("   " + ln)
        if not ok and required:
            say(f"   [!] required step failed (rc={r.returncode}); publication stopped")
        return {"step": name, "ok": ok, "rc": r.returncode,
                "secs": round((datetime.datetime.now() - started).total_seconds(), 1)}
    except FileNotFoundError:
        say(f"   [skip] not found: {args}")
        return {"step": name, "ok": False, "rc": "missing", "secs": 0}
    except Exception as e:
        say(f"   [err] {e}")
        return {"step": name, "ok": False, "rc": "error", "secs": 0}


# The downloads come first, in three lanes that reach different sources and write
# different files, so a full run waits for the longest lane rather than the sum of all
# (66 minutes end to end on 16 Nov 2026). Within a lane the order holds: the APWRIMS
# portal is asked one thing at a time, and CHIRPS's history follows its latest month.
FETCH_LANES = [
    [
        # The APWRIMS sensor history — the model's training labels. These endpoints
        # need no authentication (verified 2026-08-28), so this runs unattended like
        # the satellite sources. It walks ~670 mandals with a deliberate crawl delay,
        # so it needs well over the default timeout. Optional by design: on any
        # failure it refuses to publish a degraded pull and the previous history is
        # reused, exactly like a failed raster fetch.
        ("fetch APWRIMS sensor history",
         [PY, os.path.join(HERE, "fetch_apwrims_history.py")], False, 5400),
        # The same portal's other public dashboards: NRSC-model soil moisture, DES
        # gauge rainfall, and reservoir storage with the release into each canal.
        # About twenty requests. Optional: a feed that fails keeps its previous
        # section, which carries its own as-of date, so the page shows its age.
        ("fetch APWRIMS water context",
         [PY, os.path.join(HERE, "fetch_apwrims_context.py")], False, 900),
        # The forecast's deep soil moisture: one statewide request for each month not yet
        # held, so a few a week. Optional: without it the forecast trains on what is held.
        ("fetch soil moisture history",
         [PY, os.path.join(HERE, "fetch_soil_moisture_history.py")], False, 600),
    ],
    [
        ("fetch CHIRPS rain",    [PY, os.path.join(SCRIPTS, "fetch_chirps_rainfall.py")], False),
        # The model's own rainfall input (rain_1m / rain_3m / rain_12m), from NASA
        # POWER. Until 2026-09-19 this was loaded once and stopped at 2025-12, so every
        # 2026 month reached the model with no rainfall. Incremental: most weeks it
        # finds the last complete month already stored and fetches nothing.
        # CHIRPS at 5.5 km is the model's rainfall; this appends the one new month
        # rather than walking the archive. POWER stays as the fallback behind it.
        ("extend CHIRPS rainfall history (model input)",
         [PY, os.path.join(HERE, "fetch_chirps_history.py")], False, 1800),
        ("fetch NASA POWER rainfall (fallback)",
         [PY, os.path.join(HERE, "fetch_nasa_power_rainfall.py")], False, 2700),
    ],
    [
        # GRACE-DA publishes to a rolling "current/" URL: same filenames, new content
        # each week. Without --overwrite the downloader reuses the stale local copy
        # forever and the weekly refresh silently never updates.
        ("fetch GRACE-DA",       [PY, os.path.join(SCRIPTS, "download_nasa_grace_da.py"), "--overwrite"], False),
        ("refresh TerraClimate", [PY, os.path.join(SCRIPTS, "fetch_terraclimate_balance.py")], False),
        # IMD district forecasts and warnings. Dormant until the IMD_API_KEY secret
        # exists (it skips and writes nothing), and private until IMD_PUBLISH=1.
        ("fetch IMD forecasts (needs IMD_API_KEY)",
         [PY, os.path.join(HERE, "fetch_imd_context.py")], False, 300),
        # The ocean state. One small text file from NOAA, no account, no licence --
        # the only climate index in this project that can run unattended. Optional:
        # the monsoon watch's own numbers come from the readings and CHIRPS, so a
        # failed fetch costs the context line and nothing else.
        ("fetch ENSO index", [PY, os.path.join(HERE, "fetch_enso_index.py")], False),
        # What NOAA's forecasters expect next: four small public pages, monthly.
        # Optional: a failure, or a page that has changed shape, keeps last
        # month's outlook, which carries its own issue date.
        ("fetch ENSO outlook", [PY, os.path.join(HERE, "fetch_enso_outlook.py")], False),
    ],
]

# Fetchers that exist in the project are used; others are no-ops until wired.
STEPS = [
    # The fetch lanes only land rasters on disk. These two resample them into the
    # per-district / per-mandal context the publisher actually reads -- without them
    # the new rasters are downloaded and then ignored.
    ("resample GRACE at districts", [PY, os.path.join(HERE, "refresh_nasa_districts.py"), "--downloaded", "--defer-publish"], False),
    ("rebuild mandal rainfall/balance heat", [PY, os.path.join(SCRIPTS, "build_mandal_heat.py")], False),
    ("build holdout-safe nowcasts", [PY, os.path.join(HERE, "build_levels_engine.py")], True),
    # Rolling-origin forecast validation retrains once per quarterly cut per
    # candidate horizon, which is slow on a 2-core runner.
    ("evaluate model tasks", [PY, os.path.join(HERE, "evaluate_phase0.py")], True, 3600),
    # The released 3-month forecast. Required: the app publishes it, so a
    # silent failure would leave last week's forward numbers on screen.
    ("build released 3-month forecast", [PY, os.path.join(HERE, "build_forecast.py")], True),
    ("publish V2 app data",  [PY, os.path.join(HERE, "build_real_app_data.py")], True),
    # Each released forecast set against how forecasts made in the same month
    # after similar rain fared. Display holds require this week's labels.
    ("build forecast reliability", [PY, os.path.join(HERE, "build_forecast_reliability.py")], True),
    # One reservoir snapshot a week, added to the canal release log, then summed for the season.
    ("add up canal releases", [PY, os.path.join(HERE, "build_canal_releases.py")], False, 600),
    # Freeze this week's published forecasts and score any whose month has been measured.
    ("keep the forecast ledger", [PY, os.path.join(HERE, "build_forecast_ledger.py")], True),
    # An independent comparison only. Archived research values never feed the public forecasts.
    ("check mandal forecasts", [PY, os.path.join(HERE, "build_mandal_monitor.py")], False, 900),
    ("score separate hard-rock trial", [PY, os.path.join(HERE, "build_rock_monitor.py")], False, 900),
    # Only the separate research archive consumes these feeds. Rebuilds use cached observations.
    ("refresh CGWB research telemetry", [PY, os.path.join(HERE, "local_telemetry.py"), "--online"], False, 600),
    ("collect monthly electricity reports", [PY, os.path.join(HERE, "local_power.py"), "--online"], False, 360),
    ("freeze and score local research forecasts", [PY, os.path.join(HERE, "monitor_local.py")], False, 600),
    # Calendar-month lead validation stays separate from all public forecasts.
    ("freeze in-month three-month research calls", [PY, os.path.join(HERE, "three_month_monitor.py"), "--online"], False, 600),
    ("import authorised agricultural observations", [PY, os.path.join(HERE, "import_agriculture_inputs.py")], False),
    ("preserve private observations by availability date", [PY, os.path.join(HERE, "agriculture_trial_inputs.py")], False),
    # Whether the State's daily sensors could stand in for the monthly wells: scored each
    # month the wells publish, before any daily figure is shown. Optional: a standalone check.
    ("test the sensors against the wells", [PY, os.path.join(HERE, "build_sensor_wells_check.py")], False),
    # The field check with the Groundwater Department: its plan, and any readings filed, scored.
    ("score the field check", [PY, os.path.join(HERE, "build_field_check.py")], False),
    # Cyclone Arnab: this week's water context into its log, and the groundwater check
    # once October and November are published. Daily until 30 Nov 2026 (arnab_daily.yml).
    ("follow Cyclone Arnab", [PY, os.path.join(HERE, "build_cyclone_arnab.py")], False, 300),
    # Whether this season is recharging, measured per mandal against its own
    # past seasons. Built after the app data so it reads the history the site
    # has just published. Optional: it is a standalone page and a front-page
    # strip, and last week's file stays readable if this fails.
    ("build monsoon watch", [PY, os.path.join(HERE, "build_monsoon_watch.py")], False, 1800),
    ("build recharge efficiency", [PY, os.path.join(HERE, "build_recharge_efficiency.py")], False, 1200),
    ("build rain governed", [PY, os.path.join(HERE, "build_rain_governed.py")], False, 1200),
    # Twelve years of the water table as a byte per mandal-month, for the
    # time-lapse. Reads the series the app data step has just written, so it runs
    # after it. Optional: last week's file is a month short, not wrong.
    ("build depth time-lapse", [PY, os.path.join(HERE, "build_depth_timelapse.py")], False, 900),
    ("build mandal hydrographs", [PY, os.path.join(HERE, "build_mandal_hydrographs.py")], False, 900),
    # The official category against a decade of measured pre-monsoon depth. Reads
    # the series and the assessment the steps above have written, so it runs after
    # them. Optional: last week's file names the same places.
    ("build assessment trajectory", [PY, os.path.join(HERE, "build_assessment_trajectory.py")], False, 900),
    ("build seawater watch", [PY, os.path.join(HERE, "build_seawater_watch.py")], False, 900),
    ("build field queue", [PY, os.path.join(HERE, "build_field_queue.py")], False, 900),
    # Every mandal through the national drought manual's two triggers: weekly
    # gauge rain and dry spells, SPI, NOAA's vegetation index, NRSC soil
    # moisture, the groundwater index, and reservoirs against ten years. After
    # the app data, because the groundwater index reads the published series.
    # Optional: a failure keeps last week's file, which carries its own date.
    ("build drought watch", [PY, os.path.join(HERE, "build_drought_watch.py")], False, 1800),
    # This week in the fields: ECMWF's open forecast of reference ET and rain
    # (via Open-Meteo), NOAA's vegetation index weighted to cropland, and the
    # official groundwater assessment from INGRES; with the soil moisture just
    # fetched, they drive the Agriculture page's crop water check. After the
    # APWRIMS context, whose soil-moisture date the cross-check starts from.
    # Optional: a source that fails keeps last week's section, with its date.
    ("fetch field signals", [PY, os.path.join(HERE, "fetch_field_signals.py")], False, 1200),
    # The crop water check's live scorecard: this week's calls frozen as made, and
    # the calls of three weeks ago scored against the vegetation index. After the
    # field signals, whose forecast and soil moisture the calls are made from.
    # Optional: a week that fails is frozen or scored on the next run.
    ("score field calls", [PY, os.path.join(HERE, "score_field_calls.py")], False, 1800),
    # The summer drinking-water outlook: May depth projected from each mandal's latest
    # APWRIMS reading and its own past winters, with its leave-one-year-out record.
    # After the APWRIMS history and context (its boundary links). Optional.
    ("build summer outlook", [PY, os.path.join(HERE, "build_summer_outlook.py")], False, 300),
    # Who drinks from those wells: the Jal Jeevan Mission's public counts of rural
    # drinking-water sources, matched to mandals and set beside the outlook just
    # built. Optional: if the portal does not answer, last week's file stays.
    ("build drinking water beside the outlook", [PY, os.path.join(HERE, "build_drinking_water.py")], False, 600),
    # The tanks going into rabi: Sentinel-2's scene classification over the committed
    # tank-bed masks, 15 September to 15 October, against the same weeks since 2019.
    # Re-reads only the latest window (about a minute of small files); optional.
    ("build tank fill", [PY, os.path.join(HERE, "build_tank_fill.py")], False, 1200),
    # Where to plan summer drinking water first: the outlook's mandals heading past
    # their record, ranked by how many of the storms, monsoon, tank and water-quality
    # signs built above agree. After all four; reads only local files. Optional.
    ("rank summer drinking-water priority", [PY, os.path.join(HERE, "build_summer_priority.py")], False, 120),
    # One request for every automatic sensor's latest reading; the daily job does the same. Optional:
    # a bad day at the telemetry service keeps yesterday's file.
    ("read today's water table from the sensors", [PY, os.path.join(HERE, "fetch_apwrims_sensors.py")], False, 300),
    ("count the third cyclone", [PY, os.path.join(HERE, "build_cyclone_akvan.py")], False, 120),
    # The Crystal 3D view embeds its own dataset: the measured May series published
    # above, and next May's outlook just built for its outlook mode. Optional: a
    # failure keeps last week's view, and the test suite blocks publication if a
    # new pre-monsoon year went missing or the outlook fell out of step.
    ("rebuild Crystal view data", [PY, os.path.join(HERE, "build_crystal_data.py")], False),
    # Last of the builders: this week's headlines beside the ones the site was
    # showing (the files at HEAD), each with its own date. Optional.
    # Every figure by assembly constituency, from this week's groundwater,
    # drought and rain with the committed official geography and State
    # snapshot (those two come from a signed-in data lake pull, not this job).
    ("build constituencies", [PY, os.path.join(HERE, "build_constituencies.py")], False),
    ("build weekly changes", [PY, os.path.join(HERE, "build_weekly_changes.py")], False),
    # The Monsoon Watch checked against its sources: every figure recomputed from
    # the stored history, then a few public requests (NOAA's index, the CHIRPS
    # listing, three APWRIMS series; no login). The pages trust the receipt only
    # for the snapshot it hashes, so it runs after the last step that writes the
    # watch. Optional: a portal hiccup leaves the page saying there is no current
    # receipt, which is true, and never stops the refresh.
    ("audit Monsoon Watch against its sources",
     [PY, os.path.join(SCRIPTS, "audit_watch_sources.py"), "--online"], False, 600),
    ("validate V2 contract", [PY, os.path.join(HERE, "validate_phase0.py")], True),
]


# Steps a rebuild skips along with the lanes, keeping each one's last published file:
# builders that fetch their own sources, and the two that only re-process the rasters
# the lanes download (with no downloads they would fail and read as a broken refresh).
NETWORK_STEPS = {
    "refresh CGWB research telemetry", "collect monthly electricity reports",
    "build drought watch", "fetch field signals", "score field calls",
    "build drinking water beside the outlook", "build tank fill",
    "read today's water table from the sensors",
    "resample GRACE at districts", "rebuild mandal rainfall/balance heat",
}


def run_entry(entry, out=None):
    # Entries are (name, args, required) with an optional 4th timeout override.
    name, args, required = entry[0], entry[1], entry[2]
    timeout = entry[3] if len(entry) > 3 else DEFAULT_STEP_TIMEOUT
    result = step(name, args, required=required, timeout=timeout, out=out)
    result["required"] = required
    return result


def run_lane(lane):
    out, results = [], []
    for entry in lane:
        results.append(run_entry(entry, out))
    return out, results


def main():
    # REFRESH_MODE=rebuild (a manual run after a code change): no downloads; the model,
    # forecast and pages are rebuilt from the data already committed. The scheduled
    # Monday run is always full.
    mode = os.environ.get("REFRESH_MODE", "full").strip() or "full"
    print(f"=== Phase 3 weekly run ({mode}) · {datetime.datetime.now().isoformat(timespec='seconds')} ===")
    log = []
    failed_required = False
    if mode == "rebuild":
        for lane in FETCH_LANES:
            log += [{"step": entry[0], "ok": True, "skipped": "rebuild", "secs": 0, "required": entry[2]} for entry in lane]
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(FETCH_LANES)) as pool:
            for out, results in pool.map(run_lane, FETCH_LANES):
                print("\n".join(out), flush=True)
                log += results
    for entry in STEPS:
        name = entry[0]
        if mode == "rebuild" and name in NETWORK_STEPS:
            print(f"\n→ {name}\n   [skip] rebuild: keeps the last published file")
            log.append({"step": name, "ok": True, "skipped": "rebuild", "secs": 0, "required": entry[2]})
            continue
        if mode == "rebuild" and "--online" in entry[1]:
            # The audit still recomputes every figure; its few public requests wait for a full run.
            entry = (name, [a for a in entry[1] if a != "--online"], *entry[2:])
        result = run_entry(entry)
        log.append(result)
        if entry[2] and not result["ok"]:
            failed_required = True
            break
    run = {"ran_at": datetime.datetime.now().isoformat(timespec="seconds"), "mode": mode, "steps": log}
    os.makedirs(os.path.join(HERE, "outputs"), exist_ok=True)
    json.dump(run, open(os.path.join(HERE, "outputs", "weekly_run_log.json"), "w"), indent=2)
    ok = sum(1 for s in log if s["ok"])
    print(f"\n=== done · {ok}/{len(log)} steps ok · log -> outputs/weekly_run_log.json ===")
    if failed_required:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
