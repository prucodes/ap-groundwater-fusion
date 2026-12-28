#!/usr/bin/env python3
"""The forecast ledger: every published 3-month forecast, frozen the week it was
issued and scored when its month's reading arrives.

The rolling-origin backtest says how the method would have done. This says how
the forecasts the site actually published did, written down before anyone knew
the outcome and never changed afterwards. A track record like that cannot be
assembled after the fact, which is the point of keeping it from the start.

Each weekly refresh, after the V2 records are published:
1. freeze: this week's released forecast for every mandal (origin month, target
   month, value and its P10-P90 band) into phase3_levels/data/forecast_ledger/
   <issue date>.json. A week already frozen is never rewritten, and the weekly
   commit puts a timestamp on it that the ledger cannot alter.
2. score: for each mandal and target month, the earliest-issued forecast (the
   longest lead, so the hardest test) against the mandal's measured reading for
   that month, beside the no-change rule (the reading at the forecast's origin).
   The target must be after the issue month. Match by the original source
   series, since a district correction can change or reassign a page ID.
3. summarise into app/data/forecast_ledger.json (small, client-safe).

--backfill seeds the ledger from the weekly snapshots already in git history:
each snapshot is frozen under its own issue date with the commit that published
it, so the earliest entries are exactly what the site showed at the time.
"""
import argparse
import collections
import datetime
import hashlib
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "app", "data")
RECORDS = os.path.join(APP, "mandal_groundwater_records_v2.json")
SERIES = os.path.join(APP, "mandal_observation_series_v2.json")
LEDGER = os.path.join(HERE, "data", "forecast_ledger")
IDENTITIES = os.path.join(HERE, "data", "forecast_ledger_identity.json")
OUT = os.path.join(APP, "forecast_ledger.json")
RECORDS_IN_GIT = "app/data/mandal_groundwater_records_v2.json"
# The fewest scored forecasts the site states a verdict on (components/ForecastLedger.tsx).
MIN_TO_JUDGE = 100


def month_add(ym, n):
    year, month = divmod(int(ym[:4]) * 12 + int(ym[5:7]) - 1 + n, 12)
    return f"{year:04d}-{month + 1:02d}"


def median_or_none(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 2) if values else None


def freeze_payload(records, issued, source):
    forecasts, ids = {}, {}
    for record in records:
        f = record.get("forecast")
        if not f or f.get("releaseStatus") != "released" or f.get("value") is None:
            continue
        if f["targetDate"] <= issued[:7]:
            continue
        mid = record["identity"]["mandalId"]
        sources = record["identity"]["joinedSourceSeriesIds"]
        ids[mid] = sources[0] if len(sources) == 1 else None
        forecasts[mid] = [
            f["originPeriod"], f["targetDate"], f["value"], f.get("lower"), f.get("upper")]
    model = next((r["forecast"].get("modelVersion") for r in records if r.get("forecast")), None)
    return {"issued": issued, "source": source, "model": model, "sourceIds": ids,
            "fields": ["origin", "target", "valueM", "p10M", "p90M"], "forecasts": forecasts}


def write_once(payload):
    os.makedirs(LEDGER, exist_ok=True)
    path = os.path.join(LEDGER, f"{payload['issued']}.json")
    if os.path.exists(path) or not payload["forecasts"]:
        return False
    with open(path, "w") as handle:
        json.dump(payload, handle, separators=(",", ":"))
    return True


def records_issue_date(records):
    dates = sorted({r["forecast"].get("issueDate") for r in records if r.get("forecast")} - {None})
    return dates[-1] if dates else None


def backfill():
    log = subprocess.run(["git", "log", "--reverse", "--format=%H %cI", "--", RECORDS_IN_GIT],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    added = 0
    for line in log:
        if not line.strip():
            continue
        commit, when = line.split()
        raw = subprocess.run(["git", "show", f"{commit}:{RECORDS_IN_GIT}"], cwd=ROOT,
                             capture_output=True, text=True).stdout
        try:
            records = json.loads(raw)["records"]
        except (ValueError, KeyError):
            continue
        issued = records_issue_date(records)
        if issued and write_once(freeze_payload(records, issued, f"git {commit[:12]}, committed {when}")):
            added += 1
    return added


def observed_by_source(records):
    series = json.load(open(SERIES))["series"]
    observed = {}
    for record in records:
        identity = record["identity"]
        ids = identity["joinedSourceSeriesIds"]
        if len(ids) != 1:
            continue
        if ids[0] in observed:
            raise ValueError("A source belongs to multiple mandals")
        readings = series.get(identity["mandalId"], {}).get("observations", [])
        observed[ids[0]] = {o["period"]: o["value"] for o in readings if o.get("value") is not None}
    return observed


def moves_since(seen, origin, until):
    """Each month's reading after the origin, up to and including `until`, as metres moved since the origin."""
    start = seen.get(origin)
    return {} if start is None else {p: v - start for p, v in seen.items() if origin < p <= until}


def path(rows, origin, until):
    """The median mandal's move since the origin, month by month up to `until`, among the forecasts
    from that origin: the line a forecast's month is read along, from the same mandals as its score."""
    mine, out, month = [r for r in rows if r["origin"] == origin], [], month_add(origin, 1)
    while month <= until:
        values = [r["moves"][month] for r in mine if month in r["moves"]]
        if values:
            out.append({"month": month, "changeM": median_or_none(values), "mandals": len(values)})
        month = month_add(month, 1)
    return out


def frozen_weeks():
    weeks, mapping = [], {}
    legacy = json.load(open(IDENTITIES))
    if os.path.isdir(LEDGER):
        for name in sorted(os.listdir(LEDGER)):
            if name.endswith(".json"):
                path = os.path.join(LEDGER, name)
                blob = open(path, "rb").read()
                week, digest = json.loads(blob), hashlib.sha256(blob).hexdigest()
                if "sourceIds" not in week:
                    entry = legacy[week["issued"]]
                    if entry["sha256"] != digest:
                        raise ValueError(f"Identity index does not match {name}")
                    mapping.update(entry["changes"])
                    week["sourceIds"] = {mid: mapping[mid] for mid in week["forecasts"]}
                weeks.append((week, digest))
    if set(legacy) - {w["issued"] for w, _ in weeks}:
        raise ValueError("Incomplete historical forecast ledger")
    return weeks


def summarise(weeks, observed):
    """Keep the first-issued score intact even when two versions share a target."""
    result = _score(weeks, observed)
    grouped = collections.defaultdict(list)
    for week, digest in weeks:
        grouped[week["model"]].append((week, digest))
    result["byVersion"] = {}
    for model, runs in grouped.items():
        score = _score(runs, observed)
        result["byVersion"][model] = {k: score[k] for k in (
            "firstIssued", "lastIssued", "forecastsTracked", "scored",
            "byTarget", "pendingByTarget", "byOriginDepth")}
    return result


def _score(weeks, observed):
    first = {}  # (stable source series, target) -> earliest-issued forecast
    unmatched, late = set(), set()
    for week, _ in weeks:
        for mid, (origin, target, value, lower, upper) in week["forecasts"].items():
            source = week["sourceIds"].get(mid)
            key = (source or mid, target)
            if target <= week["issued"][:7]:
                late.add(key)
                continue
            if source not in observed:
                unmatched.add(key)
                continue
            if key not in first or week["issued"] < first[key]["issued"]:
                first[key] = {"issued": week["issued"], "model": week["model"], "origin": origin, "value": value,
                              "lower": lower, "upper": upper}
    scored, pending, waiting = [], {}, collections.defaultdict(list)
    for (source, target), f in first.items():
        seen = observed[source]
        actual = seen.get(target)
        start = seen.get(f["origin"])
        year_ago = seen.get(month_add(target, -12))
        if actual is None:
            pending[target] = pending.get(target, 0) + 1
            # What the month's test can already be read against: the latest reading since the origin.
            since = [p for p in seen if f["origin"] < p < target]
            latest = max(since) if since else None
            waiting[target].append({
                "issued": f["issued"], "origin": f["origin"], "latest": latest,
                "expected": None if start is None else f["value"] - start,
                "soFar": None if start is None or latest is None else seen[latest] - start,
                "yearAgoGap": None if year_ago is None or latest is None else year_ago - seen[latest],
                "moves": moves_since(seen, f["origin"], month_add(target, -1))})
            continue
        scored.append({"target": target, "origin": f["origin"], "model": f["model"], "start": start,
                       "error": f["value"] - actual,
                       "noChange": None if start is None else start - actual,
                       "inBand": None if f["lower"] is None or f["upper"] is None
                       else f["lower"] <= actual <= f["upper"],
                       # Metres below ground, so negative is the water table rising: what the forecast
                       # expected from its origin, what came, and where the same month stood a year before.
                       "expected": None if start is None else f["value"] - start,
                       "measured": None if start is None else actual - start,
                       "yearAgoGap": None if year_ago is None else year_ago - actual,
                       "moves": moves_since(seen, f["origin"], target)})

    def block(rows, target=None):
        if not rows:
            return None
        paired = [r for r in rows if r["noChange"] is not None]
        banded = [r for r in rows if r["inBand"] is not None]
        mae = sum(abs(r["error"]) for r in rows) / len(rows)
        errors = [round(abs(r["error"]), 6) for r in rows]
        out = {"forecasts": len(rows), "maeM": round(mae, 3),
               "withinOneMetre": sum(e <= 1 for e in errors),
               "withinTwoMetres": sum(e <= 2 for e in errors),
               "overFiveMetres": sum(e > 5 for e in errors),
               "byModel": dict(collections.Counter(r["model"] for r in rows)),
               "biasM": round(sum(r["error"] for r in rows) / len(rows), 3),
               "bandCoveragePct": round(100 * sum(r["inBand"] for r in banded) / len(banded), 1) if banded else None}
        if paired:
            model = sum(abs(r["error"]) for r in paired) / len(paired)
            base = sum(abs(r["noChange"]) for r in paired) / len(paired)
            out.update({"pairedForecasts": len(paired), "pairedMaeM": round(model, 3),
                        "noChangeMaeM": round(base, 3),
                        "gainPct": round(100 * (1 - model / base), 1) if base else None,
                        "origin": collections.Counter(r["origin"] for r in paired).most_common(1)[0][0],
                        "expectedChangeM": median_or_none(r["expected"] for r in paired),
                        "measuredChangeM": median_or_none(r["measured"] for r in paired),
                        "yearAgoMinusMeasuredM": median_or_none(r["yearAgoGap"] for r in rows)})
            if target:
                out["path"] = path(paired, out["origin"], target)
        return out

    def next_test():
        """The next month with enough forecasts to judge, and how far the water has moved since their origin."""
        due = sorted(t for t, rows in waiting.items() if len(rows) >= MIN_TO_JUDGE)
        if not due:
            return None
        target, rows = due[0], waiting[due[0]]
        common = lambda key: collections.Counter(r[key] for r in rows if r[key]).most_common(1)[0][0] \
            if any(r[key] for r in rows) else None
        return {"target": target, "forecasts": len(rows), "issued": common("issued"), "origin": common("origin"),
                "latestMonth": common("latest"),
                "expectedChangeM": median_or_none(r["expected"] for r in rows),
                "soFarChangeM": median_or_none(r["soFar"] for r in rows),
                "yearAgoMinusLatestM": median_or_none(r["yearAgoGap"] for r in rows),
                "path": path(rows, common("origin"), common("latest") or month_add(target, -1))}

    by_target = {t: block([r for r in scored if r["target"] == t], t) for t in sorted({r["target"] for r in scored})}
    return {
        "contractVersion": "1.2.0",
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "kind": "prospective_track_record",
        "rule": ("The first forecast for a source series and target month, issued before the month began, "
                 "scored against that series after measurement. Each version is also scored separately using its "
                 "own first issue, so version counts can overlap. The horizon runs from the last reading. The no-change "
                 "rule repeats the reading at the forecast's origin. Bias is forecast minus measured, metres below "
                 "ground: negative means more water was forecast than came."),
        "weeksFrozen": len(weeks),
        "firstIssued": weeks[0][0]["issued"] if weeks else None,
        "lastIssued": weeks[-1][0]["issued"] if weeks else None,
        "forecastsTracked": len(first),
        "excluded": {"unmatchedSource": len(unmatched), "lateOnly": len(late - first.keys() - unmatched)},
        "latestModel": weeks[-1][0]["model"] if weeks else None,
        "byOriginDepth": {
            label: block([r for r in scored if r["start"] is not None and lo <= r["start"] < hi])
            for label, lo, hi in [("under5", 0, 5), ("5to10", 5, 10), ("10to20", 10, 20),
                                  ("20plus", 20, float("inf"))]
        },
        "scored": block(scored),
        "byTarget": by_target,
        "pendingByTarget": dict(sorted(pending.items())),
        "nextTest": next_test(),
        "weeks": [{"issued": w["issued"], "forecasts": len(w["forecasts"]), "source": w["source"], "sha256": h}
                  for w, h in weeks],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--backfill", action="store_true", help="seed from the weekly snapshots in git history")
    args = parser.parse_args()
    if args.backfill:
        print(f"backfilled {backfill()} week(s) from git history")
    records = json.load(open(RECORDS))["records"]
    issued = records_issue_date(records)
    if issued and write_once(freeze_payload(records, issued, "weekly refresh")):
        print(f"froze {issued}")
    payload = summarise(frozen_weeks(), observed_by_source(records))
    with open(OUT, "w") as handle:
        json.dump(payload, handle, indent=1)
    s = payload["scored"]
    print(f"{payload['weeksFrozen']} weeks, {payload['forecastsTracked']} forecasts tracked; "
          + (f"{s['forecasts']} scored, MAE {s['maeM']} m vs no change {s.get('noChangeMaeM')} m, "
             f"band coverage {s['bandCoveragePct']}%" if s else "none scored yet")
          + f"; pending {payload['pendingByTarget']}")


if __name__ == "__main__":
    sys.exit(main())
