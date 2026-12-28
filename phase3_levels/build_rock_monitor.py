"""Run after the existing weekly mandal trial. Make only new same-day, research-only records."""

import datetime as dt
import hashlib
import json
from collections import Counter
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

import build_mandal_monitor as shadow
import hard_rock_trial as rock
from series_quality import screened

FOLDER = shadow.DATA / "rock_trials"
SCORE = shadow.DATA / "rock_monitor.json"
POINTS = ["public", "parallel", "specialist", "midpoint"]


def read(folder, previous):
    shadow.verify_previous(folder, previous)
    seen = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_bytes())
        if (
            data["issued"] != path.stem
            or data["status"] != "research_only"
            or data["version"] != rock.VERSION
            or data["parallelVersion"] != shadow.VERSION
        ):
            raise ValueError("Unexpected trial metadata")
        for row in data["calls"]:
            key = row["series"], row["target"]
            if (
                key in seen
                or row["target"] <= path.stem[:7]
                or row["origin"] > path.stem[:7]
                or row["target"] != shadow.ledger.month_add(row["origin"], 3)
                or row["publicIssue"] > path.stem
                or not 0 <= row["riskScore"] <= 1
                or not all(0 < row[k] < 60 for k in POINTS)
            ):
                raise ValueError("Invalid, duplicate or retrospective prediction")
            seen[key] = row
    return seen


def issue(today, previous, pairs, observed, blocked):
    latest = max(month for series in observed.values() for month in series)
    eligible = {
        sid: v
        for (ver, sid, target), (day, v) in pairs.items()
        if ver == shadow.VERSION
        and day == today
        and v["origin"] == latest
        and sid not in blocked
        and target > today[:7]
        and (sid, target) not in previous
        and target not in observed.get(sid, {})
    }
    if not eligible:
        return []
    full = rock.dataset()
    rows = rock.features(full[full.aquifer_type == "hard_rock"])
    train = rows[rows.target.notna() & (rows.target_date <= latest)]
    test = rows[(rows.date == latest) & rows.mkey.isin(eligible) & rows.target.isna()]
    if test.empty:
        return []
    scores = rock.fit(train, test)
    scores["parallel"] = scores.mkey.map({sid: v["point"] for sid, v in eligible.items()})
    scores["parallelMove"] = scores.parallel - scores.cur
    scores = scores[scores.rock.round(3).between(0, 60, inclusive="neither")].copy()
    if scores.empty:
        return []
    for name in ["eventScore", "parallelMove"]:
        scores[name + "Review"] = rock.selected(scores, name, 0.1)
    calls = []
    for row in scores.sort_values("mkey").itertuples():
        other = eligible[row.mkey]
        if row.target_date != other["target"] or abs(row.cur - observed[row.mkey][latest]) > 0.001:
            raise ValueError("Unmatched forecast origin")
        calls.append(
            dict(
                series=row.mkey,
                origin=latest,
                target=row.target_date,
                start=round(row.cur, 4),
                publicIssue=other["publishedOn"],
                publicVersion=other["publishedModel"],
                public=other["published"],
                parallel=other["point"],
                specialist=round(row.rock, 3),
                midpoint=round((row.rock + other["point"]) / 2, 3),
                riskScore=round(row.eventScore, 6),
                eventReview=bool(row.eventScoreReview),
                parallelReview=bool(row.parallelMoveReview),
            )
        )
    return calls


def score(calls, observed, blocked):
    pending, held = Counter(), Counter()
    measured = []
    for (sid, target), row in calls.items():
        actual = observed.get(sid, {}).get(target)
        if sid in blocked:
            held[target] += 1
        elif actual is None:
            pending[target] += 1
        else:
            measured.append(dict(row, actual=actual))

    def summarize(d):
        if d.empty:
            return {"n": 0}
        event = (d.actual - d.start).round(6) >= 2
        return dict(
            n=len(d),
            falls=int(event.sum()),
            mae={k: round(float((d[k] - d.actual).abs().mean()), 4) for k in POINTS},
            brier=round(float(((d.riskScore - event) ** 2).mean()), 6),
            review={k: rock.counts(d[k], event) for k in ["eventReview", "parallelReview"]},
        )

    df = pd.DataFrame(measured)
    return dict(
        pending=dict(pending),
        held=dict(held),
        overall=summarize(df),
        targets={k: summarize(g) for k, g in df.groupby("target")} if measured else {},
    )


def main():
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    prior = json.loads(SCORE.read_bytes())["archives"] if SCORE.exists() else {}
    seen = read(FOLDER, prior)
    records = json.loads(Path(shadow.ledger.RECORDS).read_bytes())["records"]
    observed = shadow.ledger.observed_by_source(records)
    blocked = screened()
    previous = json.loads(shadow.OUTPUT.read_bytes())
    if previous["asOf"] != today:
        raise ValueError("Parallel monitor has not run today")
    shadow.verify_previous(shadow.ARCHIVE, previous["trial"]["archives"])
    pairs = shadow.read_trials(shadow.ARCHIVE)
    path = FOLDER / (today + ".json")
    calls = [] if path.exists() else issue(today, seen, pairs, observed, blocked)
    if calls:
        FOLDER.mkdir(exist_ok=True)
        data = dict(
            issued=today,
            status="research_only",
            version=rock.VERSION,
            parallelVersion=shadow.VERSION,
            calls=calls,
        )
        with path.open("x") as f:
            f.write(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
        seen = read(FOLDER, prior)
    report = dict(
        asOf=today,
        version=rock.VERSION,
        status="research_only",
        n=len(seen),
        archives={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(FOLDER.glob("*.json"))},
        **score(seen, observed, blocked),
    )
    temp = SCORE.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    temp.replace(SCORE)
    print(report)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
