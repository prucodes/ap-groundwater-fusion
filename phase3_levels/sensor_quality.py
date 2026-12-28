"""Daily telemetry screening. An unusual signal is a review request, never a fault diagnosis."""
from collections import Counter
from datetime import date, timedelta, timezone, datetime
from math import ceil, isfinite
from statistics import median

import sensor_archive

LIMIT_M = 120  # Same depth screen as the weekly hand-well comparison.
FLAT_DAYS = 7
MAX_HISTORY = 14
MIN_JUMP_CM = 200
YEAR_CHANGE_M = 15


def number(x):
    return isinstance(x, (float, int)) and not isinstance(x, bool) and isfinite(x)


def valid_depth(x):
    return number(x) and 0 <= x <= LIMIT_M


def warnings(current, previous, threshold=MIN_JUMP_CM):
    """Recent snapshot depths in cm, newest first. No interpolation across gaps."""
    prior = []
    for x in previous[:MAX_HISTORY]:
        if x is None or not valid_depth(x / 100):
            break
        prior.append(x)
    flags = []
    if current == 0:
        flags.append("zero_depth")
    if len(prior) >= FLAT_DAYS - 1 and all(x == current for x in prior[:FLAT_DAYS - 1]):
        flags.append("flat_week")
    if prior and abs(current - prior[0]) >= threshold:
        changes = [a - b for a, b in zip(prior, prior[1:])]
        centre = median(changes) if len(changes) >= 6 else 0
        mad = median(abs(x - centre) for x in changes) if len(changes) >= 6 else 0
        if abs(current - prior[0] - centre) >= max(threshold, 8 * 1.4826 * mad):
            flags.append("abrupt_change")
    if len(prior) >= 2 and abs(prior[1] - prior[0]) >= threshold and abs(current - prior[1]) <= 25:
        flags.append("prior_spike")
    return flags


def identity(s):
    if not isinstance(s, dict):
        return None
    name, lat, lon = s.get("name"), s.get("lat"), s.get("lng")
    if not (isinstance(name, str) and name.strip() and number(lat) and number(lon)
            and 12 <= lat <= 20.5 and 76 <= lon <= 85.5):
        return None
    return (name.strip(), round(lat, 5), round(lon, 5))


def prepare(raw, now, archive, minimum, hours):
    """Return accepted station records plus a source-linked review list, without mutating input."""
    rows = [s for s in raw if not (isinstance(s, dict) and s.get("name") == "TOTAL" and not identity(s))]
    counts = Counter(identity(s) for s in rows)
    accepted, held = [], []
    for row in rows:
        s = row if isinstance(row, dict) else {}
        key = identity(s)
        problems = []
        if key is None or not all(isinstance(s.get(k), str) for k in ("dt", "mnm")):
            problems.append("metadata")
        elif counts[key] > 1:
            problems.append("ambiguous_identity")
        if not valid_depth(s.get("averageLevel")):
            problems.append("invalid_depth")
        stamp = s.get("egt")
        if not number(stamp) or stamp <= 0 or stamp > now.timestamp() * 1000:
            problems.append("invalid_time")
        if problems:
            fields = ("name", "lat", "lng", "dt", "mnm", "averageLevel", "lastYearLevel", "egt")
            evidence = {k: s.get(k) if number(s.get(k)) or isinstance(s.get(k), str) else None for k in fields}
            held.append({"input": evidence, "reasons": problems})
            continue
        age = (now.timestamp() * 1000 - stamp) / 3_600_000
        # Round away from zero so 48 h plus one second cannot become active.
        accepted.append(dict(s, name=key[0], hours=ceil(age * 100) / 100))
    active = [s for s in accepted if s["hours"] <= hours]
    if len(active) < minimum:
        raise ValueError(f"Only {len(active)} usable recent sensors. Keeping the prior snapshot.")
    latest = datetime.fromtimestamp(max(s["egt"] for s in active) / 1000, timezone.utc)
    day = sensor_archive.ist_day(latest.isoformat())
    if archive["days"] and day < max(archive["days"]):
        raise ValueError("Sensor response predates the archive")
    prior = [archive["days"].get((date.fromisoformat(day) - timedelta(days=i)).isoformat())
             for i in range(1, MAX_HISTORY + 1)]
    index = {tuple(s[:3]): i for i, s in enumerate(archive["stations"])}
    reviews, totals = [], Counter()
    for i, s in enumerate(accepted):
        j = index.get(identity(s))
        reasons = []
        old = s.get("lastYearLevel")
        if not valid_depth(old):
            s["lastYearLevel"] = None
            if old is not None:
                reasons.append("invalid_year_reference")
        if s["hours"] <= hours:
            past = [d["level"][j] if d and j is not None else None for d in prior]
            reasons += warnings(round(s["averageLevel"] * 100), past)
            if valid_depth(old) and abs(s["averageLevel"] - old) > YEAR_CHANGE_M:
                reasons.append("large_annual_change")
            if reasons:
                reviews.append({"station": i, "reasons": reasons})
                totals.update(reasons)
    if not any(s["lastYearLevel"] is not None for s in active):
        raise ValueError("Missing year comparisons across the network")
    quality = dict(received=len(rows), held=len(held), stale=len(accepted)-len(active), review=len(reviews),
                   reasons=dict(totals), heldReasons=dict(Counter(k for h in held for k in h["reasons"])),
                   reviews=reviews)
    return accepted, latest, quality, held
