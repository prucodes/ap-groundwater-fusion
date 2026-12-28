"""Small, traceable subsets of public releases. Nothing here feeds a prediction."""

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent / "data/monthly_pumping/verification"
STATION = "Bollupalli_1"
LAT, LON = 15.7037, 78.9343


SITES = {
    "bollupalli": (STATION, LAT, LON),
    "yerrabalem": ("Yerrabalem_1", 15.5606, 79.0154),
}


def points(d, ts, kind, site="bollupalli"):
    """An exact station and rounded coordinate match. Never use the nearby 'Bollupalli' bore."""
    if kind not in ("cg-telemetry", "cg-manual"):
        return {}
    station, lat, lon = SITES[site]
    named = d.Station.eq(station)
    coords = pd.to_numeric(d.Latitude, errors="coerce").round(4).eq(
        lat
    ) & pd.to_numeric(d.Longitude, errors="coerce").round(4).eq(lon)
    if not (named | coords).any():
        return {"status": "absent"}
    if (named != coords).any():
        return {"status": "identity_review"}
    col = d.columns[-1]
    expected = (
        "Telemetry 6 Hourly (meter)"
        if kind == "cg-telemetry"
        else "Quarterly Manual (meter)"
    )
    if not col.endswith(expected):
        return {"status": "unit_review"}
    values = pd.DataFrame(
        {
            "time": ts[named].dt.strftime("%Y-%m-%d %H:%M"),
            "raw": pd.to_numeric(d.loc[named, col], errors="coerce"),
        }
    )
    # Retain the original signed values, missing entries and duplicate times for audit.
    return {
        "status": "observed",
        "column": col,
        "readings": [
            [t, float(v) if pd.notna(v) and abs(v) < 1e10 else None]
            for t, v in values.sort_values("time").itertuples(index=False)
        ],
    }


def circuits(rows, ids=None):
    """Keep explicit holds if the utility renames, moves or drops a feeder."""

    def norm(s):
        return re.sub("[^A-Z0-9]", "", s.upper())

    if ids is None:
        ids = pd.read_csv(ROOT / "circuit_ids.csv")
    found = {}
    for r in rows:
        code = r["feeder_code"]
        if code in found:
            raise ValueError("Duplicate utility identifier")
        found[code] = r
    out = []
    for key in ids.itertuples():
        code = str(key.code)
        a = found.get(code)
        item = {
            "code": code,
            "section": key.section,
            "status": "missing",
            "input_mu": None,
            "serial": None,
        }
        if a:
            item["serial"] = a["serial"]
            pair = norm(a["station_name"]) + "|" + norm(a["feeder_name"])
            area = a["subdivision"].upper()
            if area in ("GUDUR", "GUDUR_KNL") and a["circle"].upper() == "KURNOOL":
                area = "GUDUR"
            elif area == "GUDUR":
                area = "other"
            if pair != key.pair or area != key.section:
                item["status"] = "identity_review"
            elif not 0 < a["received_mu"] < 100:
                item["status"] = "input_review"
            else:
                item.update(status="usable", input_mu=a["received_mu"])
        out.append(item)
    return out


def band_check(timeline):
    """Summarise the exploratory band. Missing six-hour slots interrupt continuity."""
    band = timeline.between(48.9, 49.3)
    runs = band.groupby((~band).cumsum()).cumsum()
    hits = timeline[band]
    before = timeline.shift(1).between(0, 48.9, inclusive="neither")
    after = timeline.shift(-1).between(0, 48.9, inclusive="neither")
    isolated = timeline[band & before & after]
    out = {
        "longest_run_slots": int(runs.max()),
        "current_run_slots": int(runs.iloc[-1]),
        "isolated_peaks": int(len(isolated)),
        "latest_band_slot_local": None,
        "following_slots": "no_hit_in_window",
    }
    if hits.empty:
        return out
    last = hits.index[-1]
    out.update(
        latest_band_slot_local=str(last),
        band_min_m=float(hits.min()),
        band_max_m=float(hits.max()),
    )
    # Only the four immediately following slots can confirm a day outside the band.
    # A value beyond it contradicts a fixed cap at this time, pending instrument review.
    follow = timeline[timeline.index > last].iloc[:4]
    if not follow.between(0, 60, inclusive="neither").all():
        state = "interrupted"
    elif len(follow) < 4:
        state = "pending"
    elif follow.lt(48.9).all():
        state = "four_shallower"
    elif follow.gt(49.3).all():
        state = "four_deeper"
    else:
        state = "mixed"
    out["following_slots"] = state
    return out


def logger_check(observation, seen):
    """A review queue, not a corrected series. Never carry yesterday's reading forward."""
    if observation.get("status") != "observed":
        return {"status": observation.get("status", "unavailable")}
    df = pd.DataFrame(observation["readings"], columns=["stamp", "raw"])
    idx = pd.to_datetime(df.stamp, format="%Y-%m-%d %H:%M")
    end = pd.Timestamp(seen).tz_convert("Asia/Kolkata").tz_localize(None)
    if (
        df.empty
        or idx.isna().any()
        or idx.max() > end
        or idx.duplicated().any()
        or (~idx.dt.hour.isin([0, 6, 12, 18]) | idx.dt.minute.ne(0)).any()
    ):
        return {"status": "clock_or_duplicate_review"}
    x = pd.Series(
        -pd.to_numeric(df.raw, errors="coerce").values, index=idx
    ).sort_index()
    # Calendar window ending at the last observed slot. A stale endpoint is explicitly flagged.
    last = x.index[-1]
    last_window = x.loc[last.normalize() - pd.Timedelta(days=13) :]
    timeline = last_window.reindex(
        pd.date_range(last.normalize() - pd.Timedelta(days=13), last, freq="6h")
    )
    flags = []
    if end - last > pd.Timedelta(days=3):
        flags.append("stale")
    if len(last_window) < 0.75 * len(timeline):
        flags.append("sparse")
    if not last_window.between(0, 60, inclusive="neither").all():
        flags.append("range_or_missing")
    if timeline.diff().abs().gt(3).any():
        flags.append("step_over_3m")
    if timeline.diff().eq(0).rolling(7).sum().eq(7).any():
        flags.append("eight_identical")
    band = last_window[last_window.between(48.9, 49.3)]
    detail = band_check(timeline)
    if detail["longest_run_slots"] >= 8:
        flags.append("sustained_near_49m")
    if len(band) >= 3:
        flags.append("possible_limit_near_49m")
    return {
        "status": "review" if flags else "screen_pass",
        "flags": flags,
        "latest_observation_local": str(last),
        "observed": len(last_window),
        "expected": len(timeline),
        "near_limit_count": len(band),
        "band_detail": detail,
        "manual_confirmation": False,
    }


def manual_check(manual, logger):
    if manual.get("status") != "observed":
        return {"status": manual.get("status", "unavailable")}
    # Manual times can represent a nominal visit date. A coincidence always needs review.
    readings = {}
    for stamp, value in logger.get("readings", []):
        readings.setdefault(stamp, []).append(value)
    pairs = []
    for stamp, value in manual["readings"]:
        if stamp < "2026-05-01":
            continue
        match = readings.get(stamp, [])
        valid = (
            value is not None
            and 0 < value < 200
            and len(match) == 1
            and match[0] is not None
            and -60 < match[0] < 0
        )
        pairs.append(
            {
                "stamp": stamp,
                "manual_m": value,
                "logger_m": -match[0] if valid else None,
                "difference_m": round(-match[0] - value, 4) if valid else None,
            }
        )
    return {"status": "review_visit" if pairs else "no_target_visit", "visits": pairs}


def power_check(book):
    out = {}
    if "circuits" not in book:
        return out
    for row in book["circuits"]:
        item = out.setdefault(row["section"], {"held": [], "input_mu": 0, "count": 0})
        item["count"] += 1
        if row["status"] != "usable":
            item["held"].append(row["code"])
        else:
            item["input_mu"] += row["input_mu"]
    for item in out.values():
        item["input_mu"] = None if item["held"] else round(item["input_mu"], 7)
    return out


def followup(receipts, read):
    """One poll only. A failed/new/ambiguous source is never replaced by an earlier successful poll."""
    data = {
        "research_only": True,
        "logger": {"status": "unavailable"},
        "manual": {"status": "unavailable"},
        "electricity": [],
    }
    sources = {}
    # These releases span 2026 to 2030. Do not combine annual editions without review.
    for item in receipts:
        key = item["key"].split("/")[0]
        if key not in ("cg-manual", "cg-telemetry", "energy"):
            continue
        if key != "energy" and "_cgwb_ap_2026_2030.csv" not in item["url"].lower():
            continue
        obj = read(item["object"]) if item["status"] != "failed" else {"held": "failed"}
        meta = {k: item.get(k) for k in ("seen_utc", "sha256", "key")}
        if key == "energy":
            data["electricity"].append(
                dict(
                    **meta,
                    quarter=obj.get("quarter_end"),
                    groups=power_check(obj),
                    status=obj.get(
                        "held", "reported" if obj.get("circuits") else "review"
                    ),
                )
            )
        else:
            if key in sources:
                sources[key] = ({}, {"held": "ambiguous_edition"})
            else:
                sources[key] = (meta, obj)
    logmeta, raw = sources.get("cg-telemetry", ({}, {}))
    manmeta, visits = sources.get("cg-manual", ({}, {}))
    for site in SITES:
        logger = raw.get(site, {"status": raw.get("held", "unavailable")})
        manual = visits.get(site, {"status": visits.get("held", "unavailable")})
        # Preserve the existing top-level Bollupalli fields for older readers.
        dest = data if site == "bollupalli" else data.setdefault(site, {})
        dest["logger"] = {**logmeta, **logger_check(logger, logmeta.get("seen_utc"))}
        dest["manual"] = {**manmeta, **manual_check(manual, logger)}
    return data
