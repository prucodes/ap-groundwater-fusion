"""Private, immutable feature history from validated department drops. Never used by the public model."""
import hashlib
import json
import os
import tempfile
from collections import defaultdict
from datetime import date

from import_agriculture_inputs import FEEDS, IST, OUTPUT, check_update, timestamp, unique_object


def preserve(snapshot, host=OUTPUT):
    """Archive only successfully imported snapshots. Idempotent after interrupted archival."""
    kind = snapshot["kind"]
    if kind not in FEEDS:
        raise ValueError("Unknown agricultural feed")
    location = host / "history" / kind
    location.mkdir(parents=True, exist_ok=True, mode=0o700)
    metadata = snapshot["provenance"]
    identifier = hashlib.sha256(metadata["exportId"].encode()).hexdigest()
    path = location / (identifier + ".json")
    if path.exists():
        prior = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
        if check_update(prior, snapshot):
            raise ValueError("Historical export changed")
        return
    with tempfile.NamedTemporaryFile(dir=location, mode="w", encoding="utf-8") as tmp:
        json.dump(snapshot, tmp, allow_nan=False)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


def as_of(kind, month, cutoff, host=OUTPUT):
    """Exact monthly totals, available and imported before cutoff. No inferred zeroes."""
    if kind not in FEEDS or cutoff.tzinfo is None:
        raise ValueError("Expected known measure and offset-aware cutoff")
    first = date.fromisoformat(month + "-01")
    last = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    if cutoff.astimezone(IST).date() < last:
        return {}
    eligible = []
    for path in (host / "history" / kind).glob("*.json"):
        batch = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
        meta = batch["provenance"]
        if (meta["periodStart"] != first.isoformat()
                or date.fromisoformat(meta["periodEnd"]).toordinal() != last.toordinal() - 1):
            continue
        known = max(timestamp(meta["availableAt"]), timestamp(batch["importedAt"]))
        if known <= cutoff:
            eligible.append((timestamp(meta["availableAt"]), batch))
    if not eligible:
        return {}
    eligible.sort(key=lambda x: x[0])
    if len(eligible) > 1 and eligible[-1][0] == eligible[-2][0]:
        raise ValueError("Ambiguous monthly revision")
    batch = eligible[-1][1]
    totals = defaultdict(lambda: defaultdict(float))
    for row in batch["rows"]:
        values = totals[row["sourceSeriesId"]]
        if kind == "canal_delivery":
            values["deliveredVolumeM3"] += row["deliveredVolumeM3"]
        else:
            # Booked areas by crop and season may overlap. Do not call them irrigated hectares.
            key = (row["season"], row["seasonYear"], row["cropCode"])
            values[key] += row["bookedAreaHa"]
    return {sid: dict(values) for sid, values in totals.items()}


def main():
    for kind in FEEDS:
        if os.getenv("AP_" + kind.upper() + "_DIR"):
            file = OUTPUT / (kind + ".json")
            if file.exists():
                preserve(json.loads(file.read_bytes(), object_pairs_hook=unique_object))


if __name__ == "__main__":
    main()
