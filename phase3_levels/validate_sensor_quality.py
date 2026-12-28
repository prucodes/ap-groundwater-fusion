"""Replay daily snapshot flags. Synthetic damage stays in memory and out of the archive."""
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path

import build_sensor_wells_check as check
import sensor_archive
from sensor_quality import MAX_HISTORY, MIN_JUMP_CM, YEAR_CHANGE_M, valid_depth, warnings


def replay(archive, threshold=MIN_JUMP_CM):
    days = archive["days"]
    totals, flags, trials, caught = Counter(), Counter(), Counter(), Counter()
    clean = deepcopy(archive)
    for day, values in sorted(days.items()):
        def at(offset):
            return days.get((date.fromisoformat(day) + timedelta(days=offset)).isoformat(), {}).get("level")

        history = [at(-i) for i in range(1, MAX_HISTORY + 1)]
        tomorrow = at(1)
        for j, cm in enumerate(values["level"]):
            if cm is None:
                continue
            totals["snapshots"] += 1
            if not valid_depth(cm / 100):
                totals["outsideRange"] += 1
                clean["days"][day]["level"][j] = None
                continue
            past = [row[j] if row else None for row in history]
            reasons = warnings(cm, past, threshold)
            year = values["yearAgo"][j]
            if year is not None:
                if not valid_depth(year / 100):
                    reasons.append("invalid_year_reference")
                elif abs(year - cm) > YEAR_CHANGE_M * 100:
                    reasons.append("large_annual_change")
            if reasons:
                totals["review"] += 1
                flags.update(reasons)
                clean["days"][day]["level"][j] = None
            if past[0] is None or not valid_depth(past[0] / 100):
                continue
            totals["adjacentPairs"] += 1
            # Tomorrow is used strictly for evaluation, never in the flag or intervention.
            if "abrupt_change" in reasons and tomorrow and tomorrow[j] is not None and valid_depth(tomorrow[j] / 100):
                totals["jumpWithFollowup"] += 1
                if abs(tomorrow[j] - past[0]) <= 25:
                    totals["returnedWithin25cm"] += 1
            if all(x is not None and valid_depth(x / 100) for x in past[:6]):
                trials["frozenWeek"] += 1
                caught["frozenWeek"] += int("flat_week" in warnings(past[5], [past[5]] * 6 + past[6:]))
            # Apply positive and negative offsets to today's observation. Retain natural noise.
            for offset in (300, 500):
                for sign in (-1, 1):
                    value = cm + sign * offset
                    if not valid_depth(value / 100):
                        continue
                    name = f"offset{offset}cm"
                    trials[name] += 1
                    caught[name] += int("abrupt_change" in warnings(value, past, threshold))
    result = dict(minJumpCm=threshold, start=min(days), through=max(days), days=len(days), stations=len(archive["stations"]),
                  counts=dict(totals), flags=dict(flags), injected={k:dict(trials=v, caught=caught[k]) for k,v in trials.items()})
    return result, clean


def compare(archive, clean):
    raw, filtered = check.sensor_months(archive), check.sensor_months(clean)
    hand = check.hand_by_boundary()
    out = {}
    for month in sorted({d[:7] for d in archive["days"]}):
        a, b = [check.estimates(hand, data, month) for data in (raw, filtered)]
        for method in ("sensorYear", "sensorMonth"):
            first = {k for k, row in a.items() if method in row}
            common = first.intersection(k for k, row in b.items() if method in row)
            if common:
                def score(rows):
                    return check.score({k:rows[k] for k in common}, method)
                out.setdefault(month, {})[method] = dict(available=len(first), original=score(a), dropFlags=score(b))
    return out


if __name__ == "__main__":
    archive = sensor_archive.load()
    result, clean = replay(archive)
    result["comparison300cm"], _ = replay(archive, 300)
    result["sameMonth"] = compare(archive, clean)
    result["archiveSha256"] = hashlib.sha256(Path(sensor_archive.ARCHIVE).read_bytes()).hexdigest()
    result["scope"] = "Stored snapshots only. Reversions and injected faults cannot establish field precision."
    (Path(__file__).resolve().parents[1]/"reports/sensor_quality_replay.json").write_text(
        json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(result)
