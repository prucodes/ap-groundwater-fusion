"""Offline intake for the proposed AP well panel. Never publish or train on submissions."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import statistics
import sys
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple, Optional

if __package__:
    from . import build_forecast_ledger as ledger
else:
    import build_forecast_ledger as ledger

APP = Path(__file__).resolve().parents[1] / "app" / "data"
PLAN_SHA = "2867c35c0c54b0c2ae0a80dd974f448723f654e8f928a2eb00dadf46bcc00eab"
ROUNDS = [(dt.date(2026, 12, 1) + dt.timedelta(days=14 * i)).isoformat() for i in range(13)]
MONTHS = sorted({day[:7] for day in ROUNDS})
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MIN_WELLS = 3
# Unique AP source membership at enrolment. Page IDs and array positions can move.
SOURCES = {
    "Amarapuram": "0f265ea9-3ee2-4122-8bea-bacf4f8da6ee",
    "Gudibanda": "822c2af5-c57b-491b-b30f-588d315973a9",
    "Madakasira": "4df6187e-7e58-4d58-b41e-fbd2134e3f28",
    "Mudigubba": "e3618e0b-5931-48c1-ab19-b262bc7eb425",
    "Rolla": "a37b2e1b-1987-4e3d-91a6-b6873d856d7f",
    "Nidadavole": "3cfb2afb-000c-44d1-b8cd-18e71aa53c1a",
    "Tallapudi": "1866f8ef-7ba7-4c46-8d44-e93236a24b74",
    "Gopalapuram": "1114eff9-37c6-4b6b-88d2-85c3efb7db8a",
    "Rajanagaram": "f441cc30-1c9a-4bdf-914f-6e31c29ea200",
    "Mandapeta": "d88c7e9d-fe40-4297-b292-06231bbaf5f4",
}
FIELDS = [
    "round_date", "district", "mandal", "village", "well_id", "well_type", "owner",
    "mp_height_m", "water_below_mp_m", "hours_since_pumping", "well_depth_m",
]
PRIVATE_FIELDS = {"latitude", "longitude", "observer", "note"}
TYPES = {"Dug well": "dug", "Bore well": "bore", "Piezometer": "piezometer"}


class PilotError(ValueError):
    """Only fixed messages and numeric file/line references can reach the CLI."""


class Visit(NamedTuple):
    mandal: str
    code: str
    day: str
    scheduled: str
    overlap: str
    hours: Decimal
    level: Optional[Decimal]
    location: str


def require(condition, message):
    if not condition:
        raise PilotError(message)


def load_plan():
    plan = json.loads((APP / "field_check.json").read_bytes())
    frozen = json.dumps({k: plan[k] for k in ("mandals", "predictions")}, sort_keys=True).encode()
    require(hashlib.sha256(frozen).hexdigest() == plan["planSha256"] == PLAN_SHA
            and plan["plannedAt"] == "2026-12-08" and plan["rounds"] == ROUNDS
            and plan["wellsPerMandal"] == 10 and plan["roundDays"] == 14, "pilot plan mismatch")
    return plan


def slots(plan):
    """Assign anonymous sampling slots, never invent well identities or depths."""
    result = {}
    for number, m in enumerate(plan["mandals"], 1):
        existing = [(v["village"], TYPES[v["wellType"]], "observation")
                    for v in m["villages"] for _ in range(v["wells"])]
        roster = existing + [("", "", "private")] * m["privateWellsToAdd"]
        require(len(roster) == plan["wellsPerMandal"], "unexpected well allocation")
        for i, (village, kind, owner) in enumerate(roster, 1):
            code = f"P{number:02}-{i:02}"
            result[code] = dict(district=m["district"], mandal=m["mandal"], village=village,
                                well_id=code, well_type=kind, owner=owner)
    return result


def number(row, key, maximum):
    raw = row[key]
    require(re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,2})?", raw), f"invalid {key}")
    value = Decimal(raw)
    require(value <= maximum, f"out of range {key}")
    return value


def read_batch(paths, plan, today):
    roster = slots(plan)
    villages = {m["mandal"]: {v["village"].lower() for v in m["villages"]} for m in plan["mandals"]}
    schedule = {(dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat(): day
                for day in ROUNDS for n in (-1, 0, 1)}
    batches, seen, identity, depths, readings = set(), set(), {}, {}, []
    for file_no, path in enumerate(paths, 1):
        line = 1
        try:
            require(path.is_file() and path.stat().st_size <= 128_000, "expected a small CSV")
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                header = next(reader, [])
                require(len(header) == len(set(header)) and set(FIELDS) <= set(header)
                        <= set(FIELDS) | PRIVATE_FIELDS | {"source_overlap"}, "unexpected or missing columns")
                batch = None
                for cells in reader:
                    line = reader.line_num
                    require(len(cells) == len(header), "wrong column count")
                    r = dict(zip(header, (c.strip() for c in cells)))
                    require(not any(r.get(k) for k in PRIVATE_FIELDS), "remove location, observer and notes")
                    code, day = r["well_id"], r["round_date"]
                    require(code in roster, "use the planned slot code")
                    slot = roster[code]
                    require(day in schedule and day <= today.isoformat(), "outside round window or future date")
                    visit = schedule[day]
                    key = (slot["district"], visit)
                    batch = batch or key
                    require(key == batch, "use one district and scheduled round per file")
                    require((code, visit) not in seen, "duplicate slot and round")
                    seen.add((code, visit))
                    for k, expected in slot.items():
                        if expected:
                            require(r[k].lower() == expected.lower(), f"slot mismatch in {k}")
                    name = slot["mandal"]
                    require(r["village"].lower() in villages[name], "unlisted village")
                    require(r["well_type"] in TYPES.values(), "invalid well_type")
                    overlap = r.get("source_overlap") or "unknown"
                    require(overlap in {"none", "yes", "unknown"}, "invalid source_overlap")
                    mp = number(r, "mp_height_m", 5)
                    hours = number(r, "hours_since_pumping", 9999)
                    fixed = (r["village"].lower(), r["well_type"], mp, overlap)
                    require(identity.setdefault(code, fixed) == fixed, "well or overlap classification changed")
                    if r["well_depth_m"]:
                        depth = number(r, "well_depth_m", 1000)
                        require(depth > 0 and depths.setdefault(code, depth) == depth, "invalid or changed well depth")
                    level = None
                    if r["water_below_mp_m"].lower() == "dry":
                        require(r["well_depth_m"], "dry requires well_depth_m")
                    else:
                        level = number(r, "water_below_mp_m", 1005) - mp
                        require(0 <= level <= 1000, "invalid depth below ground")
                    readings.append(Visit(name, code, day, visit, overlap, hours, level,
                                          f"file {file_no}, line {line}"))
                require(batch, "empty submission")
                require(batch not in batches, "combine files for the same district and round")
                batches.add(batch)
        except (UnicodeError, csv.Error, OSError):
            raise PilotError(f"file {file_no}, near line {line}: unreadable CSV") from None
        except PilotError as exc:
            raise PilotError(f"file {file_no}, line {line}: {exc}") from None
    # Depth may first become known on a later visit. Check in either file order.
    for r in readings:
        require(r.level is None or r.level <= depths.get(r.code, 1000),
                f"{r.location}: reading exceeds known well depth")
    # Partial rounds are allowed if remaining private slots can still complete each group.
    for m in plan["mandals"]:
        groups = Counter(identity[code][:2] for code, slot in roster.items()
                         if slot["owner"] == "private" and slot["mandal"] == m["mandal"] and code in identity)
        require(sum(max(3, count) for count in groups.values()) <= m["privateWellsToAdd"],
                f"{m['mandal']} private slots cannot form groups of three by village and type")
    return readings


def archive(plan, today):
    records = json.loads((APP / "mandal_groundwater_records_v2.json").read_bytes())["records"]
    ids = [r["identity"] for r in records]
    counts = Counter(s for i in ids for s in i["joinedSourceSeriesIds"])
    for m in plan["mandals"]:
        source = SOURCES[m["mandal"]]
        match = [i["joinedSourceSeriesIds"] for i in ids if i["districtName"].upper() == m["district"]
                 and i["mandalName"].upper() == m["mandal"].upper()]
        require(match == [[source]] and counts[source] == 1, "pilot source membership changed or ambiguous")
    # Use only the checked-in frozen series reader, never the weekly writer or the latest predictions.
    weeks = ledger.frozen_weeks()
    manifest = json.loads((APP / "forecast_ledger.json").read_bytes())["weeks"]
    require(weeks and len({w["issued"] for w, _ in weeks}) == len(weeks)
            and [(w["issued"], digest) for w, digest in weeks] ==
            [(w["issued"], w["sha256"]) for w in manifest], "published archive fingerprint mismatch")
    first = select_forecasts(weeks, today)
    # Keep the research arm separate. Its issue dates and available months differ.
    root = Path(ledger.LEDGER).parent / "mandal_trials"
    receipts = json.loads((APP / "forecast_monitor.json").read_bytes())["trial"]["archives"]
    require(set(receipts) == {p.name for p in root.glob("*.json")}, "research archive list changed")
    names = {source: name for name, source in SOURCES.items()}
    for filename, digest in receipts.items():
        content = (root / filename).read_bytes()
        require(hashlib.sha256(content).hexdigest() == digest, "research archive fingerprint mismatch")
        week = json.loads(content)
        require(week["status"] == "research_only" and dt.date.fromisoformat(week["issued"]) <= today
                and filename == week["issued"] + ".json", "invalid research forecast issue")
        for row in week["forecasts"]:
            source, target = row["series"], row["target"]
            if source not in names or target not in MONTHS:
                continue
            key = (names[source], target, "research/" + week["version"])
            require(key not in first and row["origin"] <= week["issued"][:7] < target
                    and ledger.month_add(row["origin"], 3) == target
                    and row["low"] <= row["point"] <= row["high"], "invalid research forecast")
            first[key] = dict(issued=week["issued"], origin=row["origin"], forecastM=row["point"],
                              p10M=row["low"], p90M=row["high"], sha256=digest)
    return first, ledger.observed_by_source(records), weeks[-1][0]["issued"], len(weeks)


def select_forecasts(weeks, today):
    names = {source: name for name, source in SOURCES.items()}
    first = {}
    for w, digest in sorted(weeks, key=lambda item: item[0]["issued"]):
        issued = dt.date.fromisoformat(w["issued"])
        require(issued <= today and w["model"] and w["fields"] == ["origin", "target", "valueM", "p10M", "p90M"],
                "unexpected archive schema or future issue")
        used = set()
        for page, (origin, target, value, lo, hi) in w["forecasts"].items():
            source = w["sourceIds"].get(page)
            if source not in names or target not in MONTHS or target <= w["issued"][:7]:
                continue
            key = (names[source], target, w["model"])
            require(key not in used, "ambiguous forecast within issue")
            used.add(key)
            require(ledger.month_add(origin, 3) == target and origin <= w["issued"][:7]
                    and math.isfinite(value) and (lo is None or math.isfinite(lo) and lo <= value)
                    and (hi is None or math.isfinite(hi) and value <= hi), "invalid frozen forecast")
            first.setdefault(key, dict(issued=w["issued"], origin=origin, forecastM=value,
                                       p10M=lo, p90M=hi, sha256=digest))
    return first


def metrics(rows):
    if not rows:
        return None
    gaps = [r["forecastM"] - r["panelMedianM"] for r in rows]
    paired = [r for r in rows if r["originReferenceM"] is not None]
    band = [r for r in rows if r["p10M"] is not None and r["p90M"] is not None]

    def mae(group, key):
        return round(statistics.fmean(abs(r[key] - r["panelMedianM"]) for r in group), 3) if group else None

    return {
        "mandalMonths": len(rows), "maeM": mae(rows, "forecastM"),
        "biasM": round(statistics.fmean(gaps), 3),
        "paired": len(paired), "pairedMaeM": mae(paired, "forecastM"),
        "noChangeMaeM": mae(paired, "originReferenceM"),
        "banded": len(band),
        "inBand": sum(r["p10M"] <= r["panelMedianM"] <= r["p90M"] for r in band) if band else None,
    }


def evaluate(plan, readings, forecasts, observed, today):
    # First collapse repeat visits to a single depth per well and calendar month.
    panels = defaultdict(lambda: defaultdict(list))
    counts, excluded = Counter(), Counter()
    for r in readings:
        counts[r.scheduled] += 1
        if r.level is None:
            excluded["dry"] += 1
        elif r.day <= plan["plannedAt"]:
            excluded["beforePlanFixed"] += 1
        elif r.overlap != "none":
            excluded["sourceOverlap" if r.overlap == "yes" else "unverifiedSource"] += 1
        elif r.hours < 6:
            excluded["recentPumping"] += 1
        else:
            panels[r.mandal, r.day[:7]][r.code].append(r.level)

    available = Counter((target, version) for _, target, version in forecasts)
    districts = {m["mandal"]: m["district"] for m in plan["mandals"]}
    comparisons, missing = defaultdict(list), []
    for (name, target), wells in sorted(panels.items()):
        pending = target >= today.isoformat()[:7]
        versions = sorted(v for m, t, v in forecasts if (m, t) == (name, target))
        if pending or len(wells) < MIN_WELLS or not versions:
            reason = "openMonth" if pending else "tooFewWells" if len(wells) < MIN_WELLS else "noFrozenForecast"
            missing.append(dict(mandal=name, target=target, usableWells=len(wells), reason=reason))
            continue
        median = statistics.median(statistics.median(values) for values in wells.values())
        for version in versions:
            f = forecasts[name, target, version]
            start = observed.get(SOURCES[name], {}).get(f["origin"])
            comparisons[target, version].append({
                "mandal": name, "district": districts[name],
                "wells": len(wells), "visits": sum(map(len, wells.values())),
                "panelMedianM": float(median), "originReferenceM": start, **f,
            })
    return {
        "kind": "local_panel_comparison", "asOfIST": today.isoformat(),
        "scope": "Sampled well medians only. No official outcome or approval. Model versions may overlap.",
        "planSha256": PLAN_SHA, "publicPlanStatus": plan["status"],
        "publicReadingsFiled": (plan["results"] or {}).get("readingsFiled", 0),
        "plannedWells": len(slots(plan)), "minimumUsableWells": MIN_WELLS,
        "visitsByRound": {day: counts[day] for day in ROUNDS},
        "submittedVisits": len(readings), "submittedWells": len({r.code for r in readings}),
        "excludedVisits": dict(sorted(excluded.items())), "pendingOrUnmatched": missing,
        "matchedMandalMonths": len(panels) - len(missing),
        "monthsWithoutFrozenTargets": sorted(set(MONTHS) - {t for t, _ in available}),
        "byTargetAndModel": [
            {"target": t, "model": v, "frozenMandals": available[t, v],
             "panelComparison": metrics(comparisons[t, v]), "matches": comparisons[t, v]}
            for t, v in sorted(available)
        ],
    }


def write_new(destination, content):
    """Only link a complete private report into place. Never replace a prior file."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, mode="w", encoding="utf-8") as temp:
        temp.write(content)
        temp.flush()
        os.fsync(temp.fileno())
        os.link(temp.name, destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="inspect plan and archive only")
    parser.add_argument("--output", type=Path, help="new private JSON file outside checkout (default stdout)")
    parser.add_argument("csv", type=Path, nargs="*", help="all district round CSVs to date")
    args = parser.parse_args(argv)
    if args.check == bool(args.csv):
        parser.error("use --check alone or supply one or more district round CSVs")
    today = dt.datetime.now(IST).date()
    try:
        plan = load_plan()
        readings = read_batch(args.csv, plan, today)
        first, observed, last_issue, weeks = archive(plan, today)
        result = evaluate(plan, readings, first, observed, today)
        result.update(mode="readiness" if args.check else "submission", weeksVerified=weeks,
                      lastIssue=last_issue, latestReferenceMonths=dict(Counter(
                          max(observed[source], default="missing") for source in SOURCES.values())))
        content = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.output:
            require(APP.parents[1] not in args.output.resolve().parents, "store reports outside this checkout")
            write_new(args.output, content)
        else:
            sys.stdout.write(content)
    except FileExistsError:
        print("Report already exists. Choose a new destination.", file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, IndexError, ValueError) as exc:
        # Do not print a submitted path, header, cell or parser exception.
        reason = str(exc) if isinstance(exc, PilotError) else "check inputs, plan, archive and destination"
        print(f"Pilot check failed, {reason}. No report written.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
