"""Freeze research forecasts beside the current publication and track first-issue scores.

The research arm is never read as a prediction by the public app. Frozen rows
contain only public source IDs and model values. Later observations enter the
score, never the forecast. A rerun cannot replace a source-month pair.
"""
import datetime as dt
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import build_forecast_ledger as ledger
from mandal_trial import DATA, ROOT, VERSION, dataset, predict
from series_quality import screened

ARCHIVE = DATA / "mandal_trials"
OUTPUT = ROOT / "app/data/forecast_monitor.json"


def depth_key(m):
    return "under5" if m < 5 else "5to10" if m < 10 else "10to20" if m < 20 else "20plus"


def season_key(target):
    month = int(target[5:])
    return "Jan-May" if month <= 5 else "Jun-Sep" if month <= 9 else "Oct-Dec"


def stats(rows):
    if not rows:
        return None
    errors = [round(abs(r["error"]), 6) for r in rows]
    paired = [r for r in rows if r["baseline"] is not None]
    band = [r["inside"] for r in rows if r["inside"] is not None]
    return {"n": len(rows), "months": len(set(r["target"] for r in rows)),
            "mae": round(mean(errors), 3), "bias": round(mean(r["error"] for r in rows), 3),
            "within1": sum(x <= 1 for x in errors), "within2": sum(x <= 2 for x in errors),
            "over5": sum(x > 5 for x in errors),
            "coveragePct": round(100 * mean(band), 1) if band else None,
            "paired": len(paired), "baselineMae": round(mean(r["baseline"] for r in paired), 3) if paired else None,
            "pairedMae": round(mean(abs(r["error"]) for r in paired), 3) if paired else None}


def summary(rows):
    def grouped(key):
        groups = defaultdict(list)
        for row in rows:
            groups[row[key]].append(row)
        return {name: stats(values) for name, values in sorted(groups.items())}
    return {"overall": stats(rows), **{k: grouped(k) for k in ("district", "depth", "season", "lead", "series")}}


def measured(sid, origin, target, value, low, high, issued, observed, district):
    source = observed[sid]
    start, actual = source.get(origin), source[target]
    days = (dt.date.fromisoformat(target + "-01") - dt.date.fromisoformat(issued)).days
    if days <= 0:
        raise ValueError("Target month has already begun")
    return {"target": target, "series": sid, "district": district, "error": value - actual,
            "baseline": None if start is None else abs(start - actual),
            "depth": depth_key(start) if start is not None else "unknown",
            "season": season_key(target), "lead": "<30 days" if days < 30 else "30–59 days" if days < 60 else "60+ days",
            "inside": None if low is None or high is None else low <= actual <= high}


def published(weeks, observed, names):
    seen, rows = set(), []
    for week, _ in sorted(weeks, key=lambda p: p[0]["issued"]):
        for mid, (origin, target, point, low, high) in week["forecasts"].items():
            sid = week["sourceIds"].get(mid)
            if (target <= week["issued"][:7] or (sid, target) in seen
                    or target not in observed.get(sid, {})):
                continue
            seen.add((sid, target))
            rows.append(measured(sid, origin, target, point, low, high, week["issued"], observed, names[sid]))
    return summary(rows)


def read_trials(folder):
    pairs = {}
    for path in sorted(folder.glob("*.json")):
        week = json.loads(path.read_text())
        if path.stem != week["issued"]:
            raise ValueError("Invalid trial date")
        for row in week["forecasts"]:
            key = week["version"], row["series"], row["target"]
            if key in pairs or row["target"] <= week["issued"][:7] or row["target"] != ledger.month_add(row["origin"], 3):
                raise ValueError("Duplicate or late trial forecast")
            if row["publishedOn"] > week["issued"]:
                raise ValueError("Comparison did not exist at trial issue")
            if not (row["low"] <= row["point"] <= row["high"] and row["support"] >= 150):
                raise ValueError("Invalid frozen forecast")
            pairs[key] = (week["issued"], row)
    return pairs


def verify_previous(folder, receipts):
    for filename, digest in receipts.items():
        if Path(filename).name != filename or hashlib.sha256((folder / filename).read_bytes()).hexdigest() != digest:
            raise ValueError("Archived trial has changed")


def append_trial(folder, date, rows):
    if not rows:
        return
    folder.mkdir(exist_ok=True, parents=True)
    data = {"version": VERSION, "issued": date, "status": "research_only", "forecasts": rows}
    path = folder / (date + ".json")
    encoded = json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n"
    with path.open("x") as f:
        f.write(encoded)


def fit_trial(records, observed, latest, blocked, pairs, today, report):
    """Score on the latest complete origin only. No stale, ambiguous or revised substitutes."""
    import pandas as pd
    forward = {}
    for sid, record in records.items():
        f = record.get("forecast")
        if not f or f["releaseStatus"] != "released" or f["originPeriod"] != latest or sid in blocked:
            continue
        if (f["targetDate"] <= today[:7] or f["issueDate"] > today
                or (VERSION, sid, f["targetDate"]) in pairs or f["targetDate"] in observed[sid]):
            continue
        forward[sid] = f
    if not forward:
        return []
    rows = dataset()
    test = rows[(rows.date == latest) & rows.mkey.isin(forward) & rows.target.isna()]
    if test.empty:
        raise ValueError("No matched origins for the trial")
    train = rows[rows.target.notna() & (rows.target_date <= latest)]
    predictions = predict(train, test, compare=False)
    # The calibration archive contains only predictions produced out of time.
    calibration = json.loads((DATA / "trial_calibration.json").read_text())
    if calibration["version"] != VERSION or latest < calibration["through"] or report["version"] != VERSION:
        raise ValueError("Invalid trial calibration")
    calls = []
    for ix, r in predictions.iterrows():
        cell = calibration["cells"].get(r.depth + "/" + r.season)
        if not cell or cell["n"] < 150:
            continue
        scale = math.sqrt(max(1., r.cur))
        f = forward[r.mkey]
        if r.target_date != f["targetDate"] or abs(r.cur - observed[r.mkey][latest]) > .001:
            raise ValueError("Prediction misaligned with the published origin")
        if not math.isfinite(cell["radius"]) or r.candidate <= 0 or r.candidate >= 60:
            continue
        # Experimental values remain archived even when unsuitable for release.
        history = report["depth"][r.depth]["candidate"]
        issues = []
        if history["coveragePct"] < 80:
            issues.append("interval_undercoverage")
        if r.depth == "20plus":
            issues.append("deep_uncertain")
        if pd.isna(rows.loc[ix, "rain_3m"]) or pd.isna(rows.loc[ix, "sm150"]):
            issues.append("missing_local_inputs")
        calls.append({"series": r.mkey, "origin": latest, "target": r.target_date,
                      "point": round(r.candidate, 3), "low": round(r.candidate - cell["radius"], 3),
                      "high": round(r.candidate + cell["radius"], 3), "support": cell["n"],
                      "alternativeLow": round(max(0., r.candidate + cell["lower"] * scale), 3),
                      "alternativeHigh": round(r.candidate + cell["upper"] * scale, 3),
                      "flags": issues, "published": f["value"], "publishedOn": f["issueDate"],
                      "publishedModel": f["modelVersion"], "publishedLow": f["lower"], "publishedHigh": f["upper"]})
    return calls


def trial_results(pairs, observed, names):
    pending, flagged, versions, differences = Counter(), Counter(), Counter(), Counter()
    candidate, public, alternative = [], [], []
    concurrent = defaultdict(lambda: {"candidate": [], "published": []})
    for (version, sid, target), (issued, f) in pairs.items():
        if version != VERSION:
            continue
        versions[f["publishedModel"]] += 1
        differences["sameDay" if issued == f["publishedOn"] else "earlierPublication"] += 1
        flagged.update(f["flags"])
        if target not in observed.get(sid, {}):
            pending[target] += 1
            continue
        for collection, point, low, high in ((candidate, "point", "low", "high"),
                                             (alternative, "point", "alternativeLow", "alternativeHigh"),
                                             (public, "published", "publishedLow", "publishedHigh")):
            issue = f["publishedOn"] if point == "published" else issued
            collection.append(measured(sid, f["origin"], target, f[point], f[low], f[high], issue, observed, names[sid]))
        if issued == f["publishedOn"]:
            group = concurrent[f["publishedModel"]]
            group["candidate"].append(candidate[-1])
            group["published"].append(public[-1])
    return {"version": VERSION, "status": "research_only", "pending": pending,
            "sameDayScored": {key: {arm: summary(values) for arm, values in group.items()}
                              for key, group in concurrent.items()}, "flags": flagged,
            "comparisonVersions": versions, "issueTiming": differences, "candidate": summary(candidate),
            "published": summary(public), "alternative": stats(alternative)}


def main():
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    records = json.loads(Path(ledger.RECORDS).read_text())["records"]
    observed = ledger.observed_by_source(records)
    by_id = {r["identity"]["joinedSourceSeriesIds"][0]: r for r in records
             if len(r["identity"]["joinedSourceSeriesIds"]) == 1}
    names = {sid: r["identity"]["districtName"] for sid, r in by_id.items()}
    blocked = screened()
    month = max(m for values in observed.values() for m in values)
    report = json.loads((ROOT / "reports/mandal_trial.json").read_text())
    if OUTPUT.exists():
        verify_previous(ARCHIVE, json.loads(OUTPUT.read_bytes())["trial"]["archives"])
    pairs = read_trials(ARCHIVE)
    if not (ARCHIVE / (today + ".json")).exists():
        calls = fit_trial(by_id, observed, month, blocked, pairs, today, report)
        append_trial(ARCHIVE, today, calls)
        pairs = read_trials(ARCHIVE)
    monitor = {"historical": {key: report[key] for key in ("start", "end", "rolling", "depth", "fixedSpatial")},
               "asOf": today, "lastMeasurement": month, "review": blocked,
               "published": published(ledger.frozen_weeks(), observed, names),
               "trial": trial_results(pairs, observed, names)}
    monitor["trial"]["archives"] = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in sorted(ARCHIVE.glob("*.json"))
    }
    temp = OUTPUT.with_suffix(".tmp")
    temp.write_text(json.dumps(monitor, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    temp.replace(OUTPUT)
    print(today, "published", monitor["published"]["overall"], "pending research", monitor["trial"]["pending"])


if __name__ == "__main__":
    main()
