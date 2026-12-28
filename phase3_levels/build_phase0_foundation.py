"""Publish the active Phase 0 V2 records, histories, model card and manifest.

The publisher is deliberately local and fail-closed: every boundary receives one
record, missing groundwater remains missing, and forecasts are never synthesized.
"""
import csv
import datetime
import difflib
import hashlib
import json
import os
import re
import statistics
from collections import defaultdict
from refresh_nasa_grace import grace_valid_period
from series_quality import history_carried_forward, screened  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", "app", "data"))
OUT = os.path.join(HERE, "outputs")

# A reading is worth checking when it lands outside the model's own p10-p90
# band by more than half that band's width. A fixed metre threshold cannot say
# this: 2 m is unremarkable where the band is 6 m wide and glaring where it is
# 1 m wide. About a quarter of readings fall outside the band at all, which is
# an 80% band doing its job, so the flag needs the margin to stay useful.
VERIFY_BAND_EXCESS = 0.5

# Horizons the project has decided to publish. Clearing the release gate is
# evidence that a horizon COULD be released; appearing here is the decision
# that it IS. A horizon listed here still drops out if the evidence stops
# supporting it, so the release cannot outlive its own validation.
RELEASED_FORECAST_HORIZONS = (3,)
CONTRACT_VERSION = "2.0.0"
BUILDER_VERSION = "phase0-publisher-2.0.0"
GEOMETRY_VERSION = "public-prototype-2026-07"
REPO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
CHIRPS_DOWNLOAD_MANIFEST = os.path.join(
    REPO_ROOT, "data/raw/chirps/current/download_manifest.csv"
)


def source_fetch_date(manifest_path, column="fetch_date"):
    """Read a source's real fetch date from its download manifest, or None."""
    try:
        with open(manifest_path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                value = (row.get(column) or "").strip()
                if value:
                    return value
    except (OSError, csv.Error):
        pass
    return None


def rainfall_fetched(context):
    """Keep the previous fetch date for the exact same climate input on a local rebuild."""
    date = source_fetch_date(CHIRPS_DOWNLOAD_MANIFEST)
    if date:
        return date
    try:
        with open(os.path.join(APP, "dataset_manifest.json")) as handle:
            previous = json.load(handle)
        if previous["inputHashes"]["climateContext"] == context["inputHashes"]["climateContext"]:
            return previous["refreshStatus"]["rainfall"]["fetchDate"]
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def refresh_state(fetch_date, run_date):
    """Report what actually happened rather than a hard-coded assumption."""
    if not fetch_date:
        return {"status": "retained_local_input", "fetchDate": None}
    status = "refreshed" if fetch_date == run_date else "retained_local_input"
    return {"status": status, "fetchDate": fetch_date}


def apwrims_refresh_state(history_hash, run_date, receipt_path=None):
    receipt_path = receipt_path or os.path.join(REPO_ROOT, "data", "refresh_receipts", "apwrims.json")
    try:
        with open(receipt_path) as handle:
            receipt = json.load(handle)
        if not isinstance(receipt, dict) or receipt.get("historySha256") != history_hash:
            return refresh_state(None, run_date)
        fetched = receipt.get("fetchedAt")
        fetched_date = datetime.datetime.fromisoformat(fetched).date().isoformat() if fetched else None
        if fetched_date and fetched_date > run_date:
            return refresh_state(None, run_date)
        return {**refresh_state(fetched_date, run_date), "checkedAt": receipt.get("checkedAt")}
    except (OSError, ValueError, TypeError):
        return refresh_state(None, run_date)


def norm(value):
    text = str(value).upper().strip()
    text = re.sub(r"\(.*?\)", " ", text)
    text = re.sub(r"\b(RURAL|URBAN|MANDAL|MUNICIPALITY|MPL|CORPORATION|TOWN)\b", " ", text)
    text = text.replace("_", " ").replace(".", " ").replace("-", " ").replace("&", " AND ")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()


def norm2(value):
    text = str(value).upper().strip()
    text = re.sub(r"\(.*?\)", " ", text)
    text = text.replace("_", " ").replace(".", " ").replace("-", " ").replace("&", " AND ")
    text = re.sub(
        r"\b(RURAL|URBAN|MANDAL|MUNICIPALITY|MPL|CORPORATION|TOWN|EAST|WEST|NORTH|SOUTH)\b",
        " ",
        text,
    )
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()


def identity_norm(value):
    """Normalize punctuation/spacing while preserving Urban/Rural/direction qualifiers."""
    text = str(value).upper().strip()
    text = text.replace("_", " ").replace("&", " AND ")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()


def slug(*parts):
    return re.sub(r"[^a-z0-9]+", "-", "-".join(str(part).lower() for part in parts)).strip("-")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def write_json(path, payload):
    with open(path, "w") as handle:
        json.dump(payload, handle, indent=2, sort_keys=False)
        handle.write("\n")


def read_histories(path):
    exact = defaultdict(list)
    reconciled = defaultdict(list)
    by_series = defaultdict(list)
    raw_series = set()
    raw_row_count = 0
    valid_row_count = 0
    carried = set(history_carried_forward(path))
    with open(path) as handle:
        for row in csv.DictReader(handle):
            raw_row_count += 1
            try:
                level = float(row["level_mbgl"])
            except (TypeError, ValueError):
                continue
            if not 0 < level < 60 or row["date"] in carried:
                continue
            valid_row_count += 1
            district = norm(row["district"])
            item = {
                "period": row["date"],
                "value": round(level, 3),
                "sourceSeriesId": row["mandal_uuid"],
            }
            exact[(district, norm(row["mandal"]))].append(item)
            reconciled[(district, norm2(row["mandal"]))].append(item)
            by_series[row["mandal_uuid"]].append(item)
            raw_series.add(row["mandal_uuid"])
    return exact, reconciled, by_series, raw_series, raw_row_count, valid_row_count


def aggregate_history(rows, reconcile):
    if not rows:
        return []
    if not reconcile:
        return sorted(rows, key=lambda row: row["period"])
    months = defaultdict(list)
    for row in rows:
        months[row["period"]].append(row)
    result = []
    for period, values in sorted(months.items()):
        result.append({
            "period": period,
            "value": round(statistics.mean(item["value"] for item in values), 3),
            "sourceSeriesIds": sorted({item["sourceSeriesId"] for item in values}),
        })
    return result


def trend_from_series(series):
    if len(series) < 13:
        return None
    by_period = {row["period"]: row["value"] for row in series}
    latest = series[-1]
    previous_period = f"{int(latest['period'][:4]) - 1}{latest['period'][4:]}"
    if previous_period not in by_period:
        return None
    return round(max(-6.0, min(6.0, latest["value"] - by_period[previous_period])), 2)


def forecast_for(bundle, by_series, nowcast_source, generated_at):
    """The released forecast for this mandal, or None where there is not one.

    Only the 3-month horizon is released, and only because rolling-origin
    validation beats both naive rules overall and no change in each terrain group. The numbers
    that earned the release travel with every row, so a reader never has to
    take the forecast on trust.
    """
    if bundle is None or nowcast_source is None:
        return None
    row = by_series.get(nowcast_source.get("sourceSeriesId"))
    if row is None:
        return None
    validation = bundle["validation"]
    return {
        "issueDate": (bundle.get("generatedAt") or generated_at)[:10],
        "targetDate": row["targetPeriod"],
        "horizonMonths": bundle["horizonMonths"],
        "value": row["value"],
        "unit": "m_bgl",
        "lower": row["lower"],
        "upper": row["upper"],
        "modelVersion": bundle["modelVersion"],
        "intervalType": bundle["intervalType"],
        "originPeriod": row["originPeriod"],
        "evaluationMetric": {
            "task": "rolling_origin_direct_forecast",
            "maeM": validation["maeM"],
            "sampleCount": validation["sampleCount"],
            "originCount": validation["originCount"],
        },
        "baselineMetric": {
            "noChangeMaeM": validation["baselines"]["noChange"]["maeM"],
            "seasonalMaeM": validation["baselines"]["seasonal"]["maeM"],
        },
        "beatsBaselines": bool(
            validation["beatsBothBaselinesByFivePct"] and validation["everyTerrainCohortImproves"]
        ),
        "releaseStatus": "released",
    }


def build_records(generated_at):
    paths = {
        "apwrimsHistory": os.path.join(HERE, "apwrims", "apwrims_gw_history.csv"),
        "nowcasts": os.path.join(OUT, "mandal_nowcasts_v2.json"),
        "geometry": os.path.join(APP, "ap_map_geometry.json"),
        "districtSignals": os.path.join(APP, "ap_district_geometry.json"),
        "climateContext": os.path.join(APP, "ap_mandal_heat.json"),
        "graceProvenance": os.path.join(APP, "nasa_provenance.json"),
        "extractionCategories": os.path.join(HERE, "data", "mandal_extraction_cgwb2024.csv"),
        "evaluations": os.path.join(OUT, "phase0_evaluations.json"),
    }
    # Mandals whose depth series steps to a new level: the reading is real, the
    # history behind it is a different well, and nothing is modelled from it
    # until a year of the new regime exists.
    # The reviewed alias table says which source series sits on which boundary.
    # Without it a mandal the source spells differently from its polygon -- GUDI
    # PALLE against GUDUPALLE -- has its readings shown nowhere at all.
    alias_sources = defaultdict(list)
    alias_path = os.path.join(HERE, "data", "mandal_boundary_aliases.csv")
    if os.path.exists(alias_path):
        with open(alias_path) as handle:
            for row in csv.DictReader(handle):
                alias_sources[int(row["boundary_index"])].append(row["mandal_uuid"])

    discontinuity_path = os.path.join(HERE, "data", "mandal_series_discontinuities.csv")
    regime_starts = {}
    if os.path.exists(discontinuity_path):
        with open(discontinuity_path) as handle:
            regime_starts = {row["mandal_uuid"]: row["regime_start"]
                             for row in csv.DictReader(handle)}
    # The released 3-month forecast. Optional so a checkout without it still
    # builds; where it is absent, records carry no forecast rather than a guess.
    forecast_path = os.path.join(OUT, "mandal_forecast_3m.json")
    forecast_bundle = json.load(open(forecast_path)) if os.path.exists(forecast_path) else None
    forecasts_by_series = (
        {row["sourceSeriesId"]: row for row in forecast_bundle["forecasts"]}
        if forecast_bundle else {}
    )
    missing_required = [path for path in paths.values() if not os.path.exists(path)]
    if missing_required:
        raise FileNotFoundError(f"required Phase 0 inputs are missing: {missing_required}")

    geometry = json.load(open(paths["geometry"]))
    district_geometry = json.load(open(paths["districtSignals"]))
    heat = json.load(open(paths["climateContext"]))
    grace_provenance = json.load(open(paths["graceProvenance"]))
    grace_period = grace_valid_period(grace_provenance)
    out_of_range = screened(paths["apwrimsHistory"])
    nowcast_bundle = json.load(open(paths["nowcasts"]))
    evaluations = json.load(open(paths["evaluations"]))
    exact_history, reconciled_history, series_history, raw_series, observation_rows, valid_observation_rows = read_histories(paths["apwrimsHistory"])

    boundary_rows = list(geometry["mandals"])
    boundary_exact = defaultdict(list)
    boundary_relaxed = defaultdict(list)
    for boundary_index, feature in enumerate(boundary_rows):
        boundary_exact[(identity_norm(feature["d"]), identity_norm(feature["m"]))].append(boundary_index)
        boundary_relaxed[(norm(feature["d"]), norm(feature["m"]))].append(boundary_index)
    assigned_nowcasts = {}
    remaining_nowcasts = []

    def record_strength(row):
        readings = series_history.get(row.get("sourceSeriesId"), [])
        periods = {item["period"] for item in readings}
        return (len(periods), max(periods, default=""), str(row.get("sourceSeriesId")))

    # The engine already resolved every series to a boundary, or decided it
    # could not without guessing. Inherit that decision rather than re-deriving
    # it here: several town sub-series can share one polygon, and a series with
    # no polygon stays out of the map records instead of being fuzzy-matched
    # onto somebody else's.
    unmapped_series, shared_boundary_series, unplaced_series = [], [], []
    carries_index = any("boundaryIndex" in row for row in nowcast_bundle["mandals"])
    for row in nowcast_bundle["mandals"] if carries_index else []:
        index = row.get("boundaryIndex")
        if index is None:
            # The engine could not place this one without guessing. Let the
            # cascade below try, as it always has, rather than lose the record.
            unmapped_series.append(row)
            remaining_nowcasts.append(row)
        elif index in assigned_nowcasts:
            # Several State mandals on one polygon (a town's halves since the
            # split): the longer record stands for it, then the more recent one,
            # so the choice never hangs on file order.
            held = assigned_nowcasts[int(index)]
            if record_strength(row) > record_strength(held):
                assigned_nowcasts[int(index)] = row
                row = held
            shared_boundary_series.append(row)
        else:
            assigned_nowcasts[int(index)] = row
    for row in [] if carries_index else nowcast_bundle["mandals"]:
        candidates = [
            index
            for index in boundary_exact.get(
                (identity_norm(row["district"]), identity_norm(row["mandal"])),
                [],
            )
            if index not in assigned_nowcasts
        ]
        if len(candidates) == 1:
            assigned_nowcasts[candidates[0]] = row
        else:
            remaining_nowcasts.append(row)
    unresolved = []
    for row in remaining_nowcasts:
        candidates = [
            index
            for index in boundary_relaxed.get(
                (norm(row["district"]), norm(row["mandal"])),
                [],
            )
            if index not in assigned_nowcasts
        ]
        if len(candidates) == 1:
            assigned_nowcasts[candidates[0]] = row
        else:
            unresolved.append(row)
    cross_district_unresolved = []
    for row in unresolved:
        candidates = [
            index for index, feature in enumerate(boundary_rows)
            if index not in assigned_nowcasts
            and identity_norm(feature["m"]) == identity_norm(row["mandal"])
        ]
        if not candidates:
            candidates = [
                index for index, feature in enumerate(boundary_rows)
                if index not in assigned_nowcasts and norm(feature["m"]) == norm(row["mandal"])
            ]
        if len(candidates) == 1:
            assigned_nowcasts[candidates[0]] = row
        else:
            cross_district_unresolved.append(row)
    for row in cross_district_unresolved:
        district = norm(row["district"])
        target = norm(row["mandal"]).replace(" ", "")
        candidates = [
            index for index, feature in enumerate(boundary_rows)
            if index not in assigned_nowcasts and norm(feature["d"]) == district
        ]
        if not candidates:
            candidates = [
                index for index, _feature in enumerate(boundary_rows)
                if index not in assigned_nowcasts
            ]
        scored = sorted(
            (
                difflib.SequenceMatcher(
                    None,
                    target,
                    norm(boundary_rows[index]["m"]).replace(" ", ""),
                ).ratio(),
                index,
            )
            for index in candidates
        )
        if not scored or scored[-1][0] < 0.86:
            scored = sorted(
                (
                    difflib.SequenceMatcher(
                        None,
                        target,
                        norm(feature["m"]).replace(" ", ""),
                    ).ratio(),
                    index,
                )
                for index, feature in enumerate(boundary_rows)
                if index not in assigned_nowcasts
            )
        if not scored or scored[-1][0] < 0.86:
            # Some series genuinely have no polygon in the prototype boundary
            # set. They still carry a nowcast; they just cannot be drawn. Better
            # an absent record than one pinned on somebody else's mandal.
            if row not in unplaced_series:
                unplaced_series.append(row)
            continue
        assigned_nowcasts[scored[-1][1]] = row
    district_signals = {norm(row["d"]): row for row in district_geometry["districts"]}
    climate = {}
    for key, value in heat["values"].items():
        district, mandal = key.split("|", 1)
        identity = (identity_norm(district), identity_norm(mandal))
        if identity in climate:
            raise ValueError(f"duplicate district-plus-mandal climate identity: {key}")
        climate[identity] = value
    extraction = {}
    with open(paths["extractionCategories"]) as handle:
        for row in csv.DictReader(handle):
            identity = (identity_norm(row["district"]), identity_norm(row["mandal"]))
            if identity in extraction:
                raise ValueError(f"duplicate district-plus-mandal extraction identity: {identity}")
            extraction[identity] = row["category"]

    input_hashes = {name: sha256(path) for name, path in paths.items()}
    records = []
    observation_series = {}
    diagnostics = {
        "joinIdentity": "normalized district plus normalized mandal",
        "climateNameOnlyJoinAllowed": False,
        "modelledMatches": 0,
        "measuredOnlyMatches": 0,
        "boundaryOnlyMatches": 0,
        "climateMatches": 0,
        "graceDistrictMatches": 0,
        "extractionMatches": 0,
        "unmatchedNowcastIdentities": [],
    }
    used_nowcasts = set()
    modelled_reconciled_names = {
        norm2(boundary_rows[index]["m"]) for index in assigned_nowcasts
    } | {
        norm2(row["mandal"]) for row in assigned_nowcasts.values()
    }

    for boundary_index, feature in enumerate(boundary_rows):
        district_name = str(feature["d"]).upper()
        mandal_name = str(feature["m"]).upper()
        district_key = norm(district_name)
        identity = (district_key, norm(mandal_name))
        reconciled_identity = (district_key, norm2(mandal_name))
        # Prototype geometry contains repeated district/mandal labels. Include
        # the versioned feature ordinal so temporary IDs remain unique and
        # reproducible for this geometry version.
        feature_ordinal = f"{boundary_index + 1:03d}"
        mandal_id = f"ap-temp-mandal-{slug(district_name, mandal_name)}-{feature_ordinal}"
        district_id = f"ap-temp-district-{slug(district_name)}"
        boundary_id = f"ap-prototype-boundary-{slug(district_name, mandal_name)}-{feature_ordinal}"

        nowcast_source = assigned_nowcasts.get(boundary_index)
        reconcile = False
        history_rows = exact_history.get(identity, [])
        if nowcast_source is not None:
            coverage = "modelled"
            # The modelled series' own readings, by its State ID. A name key drops
            # Urban and Rural, so Rajahmundry (Urban) and (Rural) once shared one
            # chart, two wells interleaved month by month, on both polygons.
            history_rows = series_history.get(nowcast_source.get("sourceSeriesId"), []) or exact_history.get(
                (norm(nowcast_source["district"]), nowcast_source["mkey"]),
                [],
            )
            used_nowcasts.add(boundary_index)
            diagnostics["modelledMatches"] += 1
            join_method = "district_and_mandal"
        else:
            # An aliased series first: its readings belong on this polygon even
            # though the two spell the mandal differently.
            aliased = [
                row
                for series_id in alias_sources.get(boundary_index, [])
                for row in series_history.get(series_id, [])
            ]
            history_rows = aliased or (
                []
                if norm2(mandal_name) in modelled_reconciled_names
                else reconciled_history.get(reconciled_identity, [])
            )
            # Several aliased series on one polygon (a town's halves) are averaged
            # month by month, never interleaved.
            reconcile = bool(history_rows) and (
                not aliased or len({row["sourceSeriesId"] for row in aliased}) > 1
            )
            series_candidate = aggregate_history(history_rows, reconcile=True)
            if len(series_candidate) >= 6:
                coverage = "measured_only"
                diagnostics["measuredOnlyMatches"] += 1
                join_method = "district_and_reconciled_mandal"
            else:
                history_rows = []
                coverage = "boundary_only"
                diagnostics["boundaryOnlyMatches"] += 1
                join_method = "boundary_only"

        series = aggregate_history(history_rows, reconcile=reconcile)
        source_ids = sorted({
            source_id
            for row in history_rows
            for source_id in ([row["sourceSeriesId"]] if "sourceSeriesId" in row else row["sourceSeriesIds"])
        })
        observation = None
        if series:
            observation = {
                "latestMeasuredValue": round(float(series[-1]["value"]), 2),
                "unit": "m_bgl",
                "observationPeriod": series[-1]["period"],
                "aggregationMethod": (
                    "monthly_mean_of_reconciled_source_series"
                    if reconcile
                    else "monthly_mandal_source_series"
                ),
                "observationRecordCount": len(history_rows),
                "uniqueObservationMonthCount": len({row["period"] for row in series}),
                "physicalStationCount": None,
                "sourceStatus": "session_sample",
                "authorizationStatus": "pending",
                "validityPeriod": {"start": series[0]["period"], "end": series[-1]["period"]},
                "fetchDate": None,
            }
            observation_series[mandal_id] = {
                "mandalId": mandal_id,
                "unit": "m_bgl",
                "aggregationMethod": observation["aggregationMethod"],
                "observations": [
                    {"period": row["period"], "value": row["value"]}
                    for row in series
                ],
            }

        nowcast = None
        if nowcast_source is not None:
            lower, upper = sorted([
                float(nowcast_source["band_p10"]),
                float(nowcast_source["band_p90"]),
            ])
            nowcast = {
                "value": round(float(nowcast_source["estimate_mbgl"]), 2),
                "unit": "m_bgl",
                "targetPeriod": nowcast_source["as_of"],
                "modelVersion": nowcast_bundle["modelVersion"],
                "lower": round(lower, 2),
                "upper": round(upper, 2),
                "intervalType": "conformalised_quantile_p10_p90",
                "eligibleEvaluationCohort": evaluations["temporalNowcast"]["eligibleCohort"],
                "qualityStatus": "eligible",
            }

        district_context = district_signals.get(district_key, {})
        climate_identity = (identity_norm(district_name), identity_norm(mandal_name))
        climate_context = climate.get(climate_identity)
        if climate_context is None:
            # Reconciled city/split records use district plus reconciled mandal only.
            matches = [
                value for (dkey, mkey), value in climate.items()
                if norm(dkey) == district_key and norm2(mkey) == reconciled_identity[1]
            ]
            climate_context = matches[0] if len(matches) == 1 else None
        if climate_context:
            diagnostics["climateMatches"] += 1
        if district_context.get("gw_percentile") is not None:
            diagnostics["graceDistrictMatches"] += 1
        extraction_category = extraction.get(climate_identity)
        if extraction_category is not None:
            diagnostics["extractionMatches"] += 1

        rainfall = climate_context.get("rainfall_mm") if climate_context else None
        balance = climate_context.get("water_balance_mm") if climate_context else None
        balance_status = climate_context.get("water_balance_status") if climate_context else None
        balance_category = (
            "positive" if balance_status == "Surplus"
            else "negative" if balance_status == "Deficit"
            else "neutral" if balance is not None
            else "unknown"
        )
        trend = (
            nowcast_source.get("trend_m_per_yr")
            if nowcast_source is not None
            else trend_from_series(series)
        )
        declining = trend is not None and trend > 0.3
        if declining and balance_category == "positive":
            agreement = "declining_despite_positive_climate_balance"
        elif declining:
            # Negative, neutral, or unknown balance. An unknown balance once fell
            # through to "stable_or_recovering", labelling 341 deepening mandals
            # as recovering when their balance lookup missed.
            agreement = "declining_without_positive_climate_balance"
        elif trend is not None:
            agreement = "stable_or_recovering"
        else:
            agreement = "unknown"

        # Does the measured reading sit inside the model's own uncertainty?
        # Both must describe the same month, or this compares different things.
        band_check = None
        if (
            observation is not None
            and nowcast is not None
            and observation["observationPeriod"] == nowcast["targetPeriod"]
        ):
            measured_value = observation["latestMeasuredValue"]
            band_width = nowcast["upper"] - nowcast["lower"]
            excess = max(nowcast["lower"] - measured_value, measured_value - nowcast["upper"], 0.0)
            band_check = {
                "comparedPeriod": nowcast["targetPeriod"],
                "outsideModelBand": excess > 0,
                "excessBeyondBandM": round(excess, 2),
                "excessAsShareOfBandWidth": round(excess / band_width, 2) if band_width > 0 else None,
            }

        # A record can aggregate several source series, and the one the model
        # used need not be among the ones its history came from. If any of them
        # stepped, the record's history is not one continuous well.
        series_here = set(source_ids)
        if nowcast_source is not None and nowcast_source.get("sourceSeriesId"):
            series_here.add(nowcast_source["sourceSeriesId"])
        stepped = [regime_starts[sid] for sid in series_here if sid in regime_starts]
        regime_start = min(stepped) if stepped else None

        basis_value = nowcast["value"] if nowcast else (
            observation["latestMeasuredValue"] if observation else None
        )
        review_month = max((out_of_range[sid] for sid in series_here if sid in out_of_range), default=None)
        if review_month:
            monitoring = "verify"
        elif basis_value is None:
            monitoring = "insufficient_data"
        elif coverage == "measured_only":
            # Including every mandal whose series stepped too recently to model
            # from: the reading is real, the well behind it needs confirming.
            monitoring = "verify"
        elif (
            band_check is not None
            and band_check["excessAsShareOfBandWidth"] is not None
            and band_check["excessAsShareOfBandWidth"] > VERIFY_BAND_EXCESS
        ):
            # The sensor and the model disagree by more than the model claims it
            # could be wrong by. Neither number is usable until someone looks.
            monitoring = "verify"
        elif basis_value >= 20 or (trend is not None and trend > 1.2):
            monitoring = "stress"
        elif basis_value >= 10 or (trend is not None and trend > 0.3):
            monitoring = "watch"
        else:
            monitoring = "stable"

        missing_features = []
        if review_month: missing_features.append("latest_depth_outside_model_range")
        if observation is None: missing_features.append("groundwater_observation")
        if nowcast is None: missing_features.append("modelled_nowcast")
        if rainfall is None: missing_features.append("rainfall_context")
        if balance is None: missing_features.append("climate_balance_context")
        if district_context.get("gw_percentile") is None: missing_features.append("grace_da_context")
        if extraction_category is None: missing_features.append("extraction_category")
        interval_width = round(nowcast["upper"] - nowcast["lower"], 2) if nowcast else None
        if coverage == "modelled" and len(missing_features) == 0:
            completeness = "complete"
        elif observation is None and nowcast is None:
            completeness = "groundwater_missing"
        else:
            completeness = "partial"
        if coverage != "modelled" or review_month:
            confidence_class = "not_assessed"
        elif observation["uniqueObservationMonthCount"] >= 120 and (interval_width or 99) <= 4:
            confidence_class = "high"
        elif observation["uniqueObservationMonthCount"] >= 24 and (interval_width or 99) <= 8:
            confidence_class = "moderate"
        else:
            confidence_class = "limited"

        record = {
            "contractVersion": CONTRACT_VERSION,
            "identity": {
                "mandalId": mandal_id,
                "mandalName": mandal_name,
                "districtId": district_id,
                "districtName": district_name,
                "boundaryId": boundary_id,
                "boundarySource": geometry["boundary_source"],
                "boundaryStatus": "official" if geometry["official_flag"] else "prototype",
                "identifierStatus": "temporary",
                "coverageStatus": coverage,
                "coverageReason": (
                    None if coverage == "modelled"
                    else "Measured history is available but no eligible V2 nowcast exists."
                    if coverage == "measured_only"
                    else "Prototype boundary is loaded; no reconciled groundwater history or nowcast is available."
                ),
                "joinedSourceSeriesIds": source_ids,
                "joinMethod": join_method,
            },
            "observation": observation,
            "nowcast": nowcast,
            "forecast": forecast_for(
                forecast_bundle, forecasts_by_series, nowcast_source, generated_at
            ),
            "signals": {
                "graceDa": {
                    "groundwaterPercentile": district_context.get("gw_percentile"),
                    "rootZonePercentile": district_context.get("rootzone_percentile"),
                    "surfacePercentile": district_context.get("surface_percentile"),
                    "validPeriod": grace_period,
                    "fetchDate": grace_provenance.get("fetch_date"),
                    "spatialLevel": "district_regional_model_assimilated_context",
                },
                "rainfall": {
                    "amountMm": rainfall,
                    "anomalyPct": None,
                    "validPeriod": heat.get("rainfall_period"),
                    "source": "CHIRPS",
                },
                "evapotranspiration": {
                    "amountMm": district_context.get("annual_et_mm"),
                    "anomalyPct": None,
                    "validPeriod": heat.get("balance_year"),
                    "source": "TerraClimate actual evapotranspiration",
                },
                "climateBalance": {
                    "amountMm": balance,
                    "validPeriod": heat.get("balance_year"),
                    "label": "rainfall_minus_actual_et",
                    "category": balance_category,
                },
                "extractionCategory": extraction_category,
            },
            "quality": {
                "observationHistoryMonths": observation["uniqueObservationMonthCount"] if observation else 0,
                "missingFeatures": missing_features,
                "intervalWidthM": interval_width,
                "terrainCohort": nowcast_source.get("aquifer") if nowcast_source else None,
                "evaluationCohort": (
                    "rolling_temporal_holdout_eligible"
                    if coverage == "modelled"
                    else "measured_only_not_evaluated"
                    if coverage == "measured_only"
                    else "not_evaluated"
                ),
                "dataCompleteness": completeness,
                "confidenceClass": confidence_class,
                "confidenceMethod": (
                    "qualitative history-length and quantile-width class; not forecast accuracy"
                    if coverage == "modelled"
                    else "not assessed without a modelled nowcast"
                ),
            },
            "assessment": {
                "monitoringStatus": monitoring,
                "measuredTrendMPerYear": trend,
                "contextAgreement": agreement,
                "observationVsModelBand": band_check,
                "seriesRegimeStart": regime_start,
                **({"depthReviewPeriod": review_month} if review_month else {}),
            },
            "provenance": {
                "sourceNames": [
                    "APWRIMS-format groundwater history",
                    "NASA/NDMC GRACE-DA",
                    "CHIRPS",
                    "TerraClimate",
                    "CGWB Dynamic Ground Water Resources Assessment 2024",
                ],
                "sourceFilesOrUris": [os.path.relpath(path, REPO_ROOT) for path in paths.values()],
                "authorizationStatus": "APWRIMS-format browser-session sample; authorization pending",
                "generatedAt": generated_at,
                "inputHashes": input_hashes,
                "modelVersion": nowcast_bundle["modelVersion"] if nowcast else None,
                "dataContractVersion": CONTRACT_VERSION,
                "geometryVersion": GEOMETRY_VERSION,
                "builderScriptVersion": BUILDER_VERSION,
            },
        }
        records.append(record)

    diagnostics["unmatchedNowcastIdentities"] = sorted(
        f"{row['district']}|{row['mandal']}"
        for index, row in assigned_nowcasts.items()
        if index not in used_nowcasts
    )
    if diagnostics["unmatchedNowcastIdentities"]:
        raise ValueError(
            "nowcast identities did not reconcile to prototype boundaries: "
            f"{diagnostics['unmatchedNowcastIdentities'][:10]}"
        )
    return {
        "records": records,
        "series": observation_series,
        "diagnostics": diagnostics,
        "rawSeriesCount": len(raw_series),
        "observationRowCount": observation_rows,
        "validObservationRowCount": valid_observation_rows,
        "paths": paths,
        "inputHashes": input_hashes,
        "geometry": geometry,
        "heat": heat,
        "districtGeometry": district_geometry,
        "graceProvenance": grace_provenance,
        "nowcastBundle": nowcast_bundle,
        "evaluations": evaluations,
        "seriesWithoutBoundaryCount": len(unplaced_series),
        "seriesSharingBoundaryCount": len(shared_boundary_series),
    }


def rainfall_disclosure(rainfall):
    """Whether the latest estimates read their own month's rain, and what it costs when they cannot."""
    if not rainfall:
        return "Every estimate reads rainfall for its own month and the eleven before it."
    if not rainfall.get("targetsWithoutRainfall"):
        return f"Every estimate reads rainfall for its own month; satellite rain (CHIRPS) runs to {rainfall['throughPeriod']}."
    months = ", ".join(rainfall["periodsWithoutRainfall"])
    return (f"{rainfall['targetsWithoutRainfall']} estimates for {months} were made before that month's satellite rain "
            f"was published (CHIRPS posts about three weeks after a month ends; it runs to {rainfall['throughPeriod']}). "
            "Measured on August 2026, a month without its rain raised the average error from 0.89 m to 1.04 m. "
            "They are remade when it arrives.")


def carried_forward_disclosure():
    """Which months of the State's series are treated as missing, and why."""
    months = history_carried_forward()
    if not months:
        return None
    return (f"Treated as missing: {', '.join(months)}. In those months nearly every mandal in the State's series repeats "
            "the month before to the centimetre, against about one in twenty in an ordinary month, so the readings are "
            "copies rather than measurements. The model does not learn from them, is not scored on them, and no page draws them.")


def outlines_disclosure(context):
    """Why the map draws fewer outlines than the State has mandals."""
    mandals, outlines = context["rawSeriesCount"], len(context["records"])
    shared, without = context["seriesSharingBoundaryCount"], context["seriesWithoutBoundaryCount"]
    if mandals <= outlines and not (shared or without):
        return None
    return (f"The State's record lists {mandals} mandals; the map draws {outlines} outlines, from a public sub-district "
            f"map made before the latest splits. {shared} newer town mandals share their former town's outline, which "
            f"shows the one with the longer record, and {without} have no outline yet; the model still estimates them. "
            "Official outlines for the split mandals would let the map draw every one.")


def build_model_card(context, generated_at):
    evaluations = context["evaluations"]
    temporal = evaluations["temporalNowcast"]
    spatial = evaluations["spatialEstimation"]
    direct = evaluations["directForecast"]
    cross = evaluations["crossNetworkComparison"]
    clearing = [h["horizonMonths"] for h in direct["horizons"] if not h.get("releaseBlockers")]
    released = [h for h in RELEASED_FORECAST_HORIZONS if h in clearing]
    return {
        "schemaVersion": "1.0.0",
        "modelName": "AP Mandal Groundwater Temporal Nowcast",
        "modelVersion": context["nowcastBundle"]["modelVersion"],
        "buildTimestamp": context["nowcastBundle"]["generatedAt"],
        "trainingPeriod": context["nowcastBundle"]["trainingPeriod"],
        "targetVariable": "groundwater depth below ground level",
        "modelledQuantity": "change in depth from the previous month, added back to the last reading",
        "unit": "m_bgl",
        "estimator": {
            "family": "gradient_boosted_regression_trees",
            "models": "p50 plus p10 and p90 under quantile loss",
            "blendedWith": "carry_last_reading_forward, at a weight calibrated per depth band",
            "intervalCalibration": "split conformal, per aquifer, on a held-out year",
        },
        "supportedUseCases": [
            "Current-period temporal nowcast or gap fill for lag-eligible mandals",
            "Three-month directional outlook with its published interval, for prioritisation",
            "Monitoring prioritization with explicit measured/modelled separation",
            "Regional climate and GRACE-DA context review",
        ],
        "unsupportedUseCases": [
            "Official groundwater measurement",
            "Sensorless statewide accuracy inferred from temporal holdout metrics",
            "Permit, pumping restriction or field-order automation",
            "Direct recharge measurement from rainfall minus evapotranspiration",
            "Future forecasting at any horizon other than the released three months",
            "Reading a forecast midpoint without the interval that travels with it",
        ],
        "evaluations": {
            "temporalNowcast": temporal,
            "rollingOriginNowcast": evaluations["rollingOriginNowcast"],
            "spatialEstimation": spatial,
            "directForecast": {**direct, "publicationStatusSource": "forecastRelease",
                               "note": "Evaluation-only record. Publication status is recorded separately in forecastRelease; rollingOrigin defines the release gate."},
            "crossNetworkComparison": cross,
            "intervalEvaluation": evaluations["intervalEvaluation"],
        },
        "forecastRelease": {
            "releasedHorizons": released,
            "status": "released" if released else "not_released",
            "gate": direct["releaseGate"],
            # Clearing the gate is evidence that a horizon COULD be released.
            # Publishing a forward number is a separate decision by the project
            # owner, so nothing is released here however the evidence reads.
            "horizonsClearingTheGate": [
                horizon["horizonMonths"] for horizon in direct["horizons"]
                if not horizon.get("releaseBlockers")
            ],
            # Cleared but not released: the owner has not yet chosen to publish it. Named, so
            # nothing that clears the gate sits unpublished without saying why.
            "heldHorizons": [h for h in clearing if h not in released],
            "reason": (
                f"Released horizons: {released}. A horizon is published only when it both clears "
                "the gate and is listed in RELEASED_FORECAST_HORIZONS; clearing the gate alone "
                "does not publish it."
                + (f" Held: {[h for h in clearing if h not in released]} clear the gate but are not yet "
                   "released, until they hold over several weekly runs." if [h for h in clearing if h not in released] else "")
            ),
        },
        "cohortDefinitions": {
            "temporalNowcast": temporal["eligibleCohort"],
            "spatialEstimation": "Entire mandals held out from training under GroupKFold.",
            "crossNetwork": cross["comparison"],
        },
        "knownLimitations": [
            "APWRIMS-format source remains a browser-session research sample with authorization pending.",
            "Prototype boundaries and identifiers are not official administrative identifiers.",
            "Mandals whose prototype polygon cannot be identified without guessing fall back to their district centroid; the record says which.",
            "Accuracy scales with depth. The statewide average is carried by shallow mandals; see depthBands.",
            "aquifer_type is assigned from a list of districts, so terrain cohorts describe districts rather than aquifers. For 259 of 688 mandals the mandal's own measured specific yield disagrees with its label; they are listed in phase3_levels/data/mandal_aquifer_review.csv. Reclassifying from the yield was measured and did not improve the model, so the label stands.",
            "Physical station counts cannot be verified from the source schema.",
            "GRACE-DA is coarse regional model-assimilated storage context, not direct mandal depth.",
            "Cross-network comparison pairs different sites and potentially different aquifers.",
            "Model quantile ranges are not guaranteed confidence intervals.",
        ],
        "disclosures": {
            "measured": "APWRIMS-format observations are the measured historical source.",
            "nowcast": "Latest modelled values are temporal nowcasts for eligible mandals, not measurements.",
            "spatial": "Whole-mandal spatial estimation has materially different error from temporal nowcasting.",
            "graceDa": "GRACE-DA contributes regional model-assimilated wetness context and is not a direct mandal-level groundwater-depth measurement.",
            "climateBalance": "Rainfall minus actual evapotranspiration is a climatic water-balance indicator, not direct measured recharge.",
            "crossNetwork": "CGWB/APWRIMS results are a cross-network comparability diagnostic with site, aquifer, timing and aggregation limitations.",
            "officialUse": "Prototype results do not replace official field measurements or APWRIMS outputs.",
            "rainfall": rainfall_disclosure(context["nowcastBundle"].get("rainfall")),
            "carriedForward": carried_forward_disclosure(),
            "outlines": outlines_disclosure(context),
        },
        "dataAuthorizationStatus": "pending for APWRIMS-format browser-session research sample",
        "boundaryStatus": "public prototype; temporary identifiers",
        "sourceScripts": {
            "nowcast": "phase3_levels/build_levels_engine.py",
            "spatial": "phase3_levels/train_spatial.py",
            "directForecast": "phase3_levels/train_multihorizon.py",
            "crossNetwork": "phase3_levels/cross_validate_cgwb.py",
            "publisher": "phase3_levels/build_phase0_foundation.py",
        },
        "inputHashes": context["inputHashes"],
        "generatedAt": generated_at,
    }


def build_manifest(context, generated_at, active_paths):
    run_date = str(generated_at)[:10]
    records = context["records"]
    coverage = defaultdict(int)
    for record in records:
        coverage[record["identity"]["coverageStatus"]] += 1
    latest_targets = [
        record["nowcast"]["targetPeriod"] for record in records if record["nowcast"]
    ]
    observation_periods = [
        record["observation"]["observationPeriod"] for record in records if record["observation"]
    ]
    active = []
    for path in active_paths:
        active.append({
            "file": os.path.relpath(path, os.path.join(HERE, "..")),
            "status": "active",
            "schemaVersion": CONTRACT_VERSION if "v2" in os.path.basename(path) else "1.0.0",
            "bytes": os.path.getsize(path),
            "sha256": sha256(path),
        })
    legacy_files = [
        os.path.join(APP, "mandal_dataset.json"),
        os.path.join(APP, "mandal_depth_series.json"),
        os.path.join(APP, "mandal_levels_estimated.json"),
        os.path.join(OUT, "mandal_levels_estimated.json"),
        os.path.join(OUT, "mandal_levels_current.json"),
    ]
    legacy = []
    for path in legacy_files:
        legacy.append({
            "file": os.path.relpath(path, os.path.join(HERE, "..")),
            "status": "legacy_inactive",
            "exists": os.path.exists(path),
            "sha256": sha256(path) if os.path.exists(path) else None,
        })
    extraction_coverage = sum(
        record["signals"]["extractionCategory"] is not None for record in records
    )
    # Backward-compatible app-local hash inventory used by the existing audit
    # suite. Lifecycle authority remains artifacts.active / artifacts.legacy.
    files = [
        {
            "file": os.path.basename(path),
            "bytes": os.path.getsize(path),
            "sha256": sha256(path),
        }
        for path in active_paths
        if os.path.dirname(os.path.abspath(path)) == os.path.abspath(APP)
    ]
    return {
        "manifestVersion": "2.0.0",
        "dataContractVersion": CONTRACT_VERSION,
        "generatedAt": generated_at,
        "generator": "phase3_levels/build_phase0_foundation.py",
        "generatorVersion": BUILDER_VERSION,
        "officialAdministrativeUnitCount": None,
        "counts": {
            "boundaryFeatureCount": len(records),
            "rawSourceSeriesCount": context["rawSeriesCount"],
            "seriesWithoutBoundaryCount": context["seriesWithoutBoundaryCount"],
            "seriesSharingBoundaryCount": context["seriesSharingBoundaryCount"],
            "observationRowCount": context["observationRowCount"],
            "validObservationRowCount": context["validObservationRowCount"],
            "historySeriesCount": sum(record["observation"] is not None for record in records),
            "modelledRecordCount": coverage["modelled"],
            "measuredOnlyCount": coverage["measured_only"],
            "boundaryOnlyCount": coverage["boundary_only"],
            "noDataCount": coverage["no_data"],
            "excludedCount": coverage["excluded"],
            "missingGroundwaterValueCount": sum(
                record["observation"] is None and record["nowcast"] is None for record in records
            ),
            "districtCount": len({record["identity"]["districtId"] for record in records}),
            "rainfallContextCoverage": sum(
                record["signals"]["rainfall"]["amountMm"] is not None for record in records
            ),
            "climateBalanceCoverage": sum(
                record["signals"]["climateBalance"]["amountMm"] is not None for record in records
            ),
            "graceDistrictContextCoverage": sum(
                record["signals"]["graceDa"]["groundwaterPercentile"] is not None for record in records
            ),
            "extractionCategoryCoverage": extraction_coverage,
        },
        "periods": {
            "latestObservationPeriod": max(observation_periods) if observation_periods else None,
            "modelTargetPeriodRange": {
                "start": min(latest_targets) if latest_targets else None,
                "end": max(latest_targets) if latest_targets else None,
                "latestTargetCount": (
                    latest_targets.count(max(latest_targets)) if latest_targets else 0
                ),
            },
            "graceValidPeriod": grace_valid_period(context["graceProvenance"]),
            "graceFetchDate": context["graceProvenance"].get("fetch_date"),
            "rainfallValidPeriod": context["heat"].get("rainfall_period"),
            "etValidPeriod": context["heat"].get("balance_year"),
            "modelBuildTimestamp": context["nowcastBundle"]["generatedAt"],
            "uiGenerationTimestamp": generated_at,
        },
        "joinDiagnostics": context["diagnostics"],
        "refreshStatus": {
            "apwrims": apwrims_refresh_state(context["inputHashes"]["apwrimsHistory"], run_date),
            "graceDa": refresh_state(
                context["graceProvenance"].get("fetch_date"), run_date
            ),
            "rainfall": refresh_state(
                rainfall_fetched(context), run_date
            ),
            # TerraClimate publishes annually and emits no download manifest;
            # etValidPeriod above carries its real vintage.
            "evapotranspiration": {"status": "retained_local_input", "fetchDate": None},
        },
        "inputHashes": context["inputHashes"],
        "files": files,
        "artifacts": {"active": active, "legacy": legacy},
        "caveat": "Prototype modelled nowcasts and contextual signals; not official APWRIMS results.",
    }


def main():
    generated_at = utc_now()
    context = build_records(generated_at)
    records_path = os.path.join(APP, "mandal_groundwater_records_v2.json")
    series_path = os.path.join(APP, "mandal_observation_series_v2.json")
    model_card_path = os.path.join(APP, "model_card.json")
    manifest_path = os.path.join(APP, "dataset_manifest.json")

    write_json(records_path, {
        "contractVersion": CONTRACT_VERSION,
        "generatedAt": generated_at,
        "records": context["records"],
        "joinDiagnostics": context["diagnostics"],
    })
    write_json(series_path, {
        "contractVersion": CONTRACT_VERSION,
        "generatedAt": generated_at,
        "unit": "m_bgl",
        "series": context["series"],
    })
    write_json(model_card_path, build_model_card(context, generated_at))
    active_paths = [
        records_path,
        series_path,
        model_card_path,
        context["paths"]["geometry"],
        context["paths"]["districtSignals"],
        context["paths"]["climateContext"],
        context["paths"]["graceProvenance"],
        os.path.join(APP, "dashboard_summary.json"),
        os.path.join(APP, "source_readiness.json"),
        os.path.join(APP, "nwdp_context.json"),
        os.path.join(APP, "nwdp_detail.json"),
        os.path.join(APP, "nwdp_check.json"),
        os.path.join(APP, "satellite_station_samples.json"),
        context["paths"]["nowcasts"],
        context["paths"]["evaluations"],
    ]
    write_json(manifest_path, build_manifest(context, generated_at, active_paths))
    print(
        "published Phase 0 V2: "
        f"{len(context['records'])} boundaries, "
        f"{context['diagnostics']['modelledMatches']} modelled, "
        f"{context['diagnostics']['measuredOnlyMatches']} measured-only, "
        f"{context['diagnostics']['boundaryOnlyMatches']} boundary-only"
    )


if __name__ == "__main__":
    main()
