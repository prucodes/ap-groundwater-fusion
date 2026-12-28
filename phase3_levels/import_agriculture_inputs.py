"""Validate authorized mandal aggregates from a local drop. See docs/agriculture_inputs/README.md."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = ROOT / "app/data/water_context.json"
OUTPUT = ROOT / "data/private/agriculture"
IST = timezone(timedelta(hours=5, minutes=30))
UTC = timezone.utc
VERSION = "1.0.0"
FEEDS = {
    "crop_booking": {
        "source": "AP_AGRICULTURE_EPANTA",
        "measure": "registered_crop_area",
        "grain": "mandal_crop_season",
        "unit": "ha",
    },
    "canal_delivery": {
        "source": "AP_WATER_RESOURCES",
        "measure": "metered_field_inlet_volume",
        "grain": "mandal_canal_command",
        "unit": "m3",
    },
}
OPTIONAL = ("sowingStart", "sowingEnd", "observedStage", "stageObservedOn")
COMMON = ("sourceSeriesId", "mandalLgdCode", "fieldCount")
COLUMNS = {
    "crop_booking": COMMON + ("cropCode", "season", "seasonYear", "bookedAreaHa") + OPTIONAL,
    "canal_delivery": COMMON + ("canalId", "commandAreaId", "deliveredVolumeM3"),
}
DIMENSIONS = {
    "crop_booking": ("sourceSeriesId", "cropCode", "season", "seasonYear"),
    "canal_delivery": ("sourceSeriesId", "canalId", "commandAreaId"),
}
META = {"exportId", "crosswalkId", "periodStart", "periodEnd", "availableAt",
        "rowCount", "sha256", "sourceFields"}
MANDAL_UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class InvalidExport(ValueError):
    """Safe to log. Never include input values, credentials or file paths."""


def require(condition, reason):
    if not condition:
        raise InvalidExport(reason)


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def day(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            "expected ISO calendar date")
    return date.fromisoformat(value)


def timestamp(value):
    require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-](?:0[0-9]|1[0-4]):[0-5][0-9])", value)
        and not value.endswith("-00:00") and not re.search(r"[+-]14:(?!00)", value),
        "expected timestamp with known time zone")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def mandal_pairs(context):
    """Only exact, one-to-one APWRIMS UUID and LGD matches. No boundary inference."""
    rows = json.loads(context.read_bytes(), object_pairs_hook=unique_object)["rainfall"]["mandals"]
    uuids = Counter(r["uuid"] for r in rows)
    codes = Counter(r["lgdCode"] for r in rows)
    return {(r["uuid"], r["lgdCode"]) for r in rows
            if isinstance(r["uuid"], str) and MANDAL_UUID.fullmatch(r["uuid"])
            and isinstance(r["lgdCode"], str) and re.fullmatch(r"[0-9]+", r["lgdCode"])
            and uuids[r["uuid"]] == codes[r["lgdCode"]] == 1}


def code(value):
    return isinstance(value, str) and CODE.fullmatch(value) and value.lower() not in {
        "unknown", "na", "none", "null", "total", "all", "other", "placeholder"}


def validate_manifest(kind, meta, raw, now):
    spec = FEEDS[kind]
    require(isinstance(meta, dict) and set(meta) == set(spec) | META, "invalid manifest keys")
    require(all(meta[k] == v for k, v in spec.items()), "wrong source, measure, aggregate grain or unit")
    require(code(meta["exportId"]) and code(meta["crosswalkId"]), "missing export or crosswalk reference")
    require(type(meta["rowCount"]) is int and meta["rowCount"] > 0, "invalid row count")
    require(hashlib.sha256(raw).hexdigest() == meta["sha256"], "CSV checksum mismatch")
    fields = meta["sourceFields"]
    require(isinstance(fields, dict) and set(fields) == set(COLUMNS[kind])
            and all(code(v) or (k in OPTIONAL and v is None) for k, v in fields.items()),
            "incomplete source field mapping")
    for field in fields.values():
        if field is not None:
            require(not re.search(r"headworks|reservoir|release|allocation|schedul|estimate|proxy|"
                                  r"forecast|modelled|modeled|cusec|aadhaar|farmer|mobile|parcel", field, re.I),
                    "incompatible source field")
    start, end = day(meta["periodStart"]), day(meta["periodEnd"])
    available = timestamp(meta["availableAt"])
    # Inclusive IST dates. A full day's volume cannot be known before that day closes.
    require(start <= end < available.astimezone(IST).date() and available <= now,
            "invalid period, premature release or future availability")
    return start, end


def aggregate_key(kind, row):
    return tuple(row[k] for k in DIMENSIONS[kind])


def validate_row(kind, row, pairs, start, end):
    uid = row["sourceSeriesId"]
    require((uid, row["mandalLgdCode"]) in pairs, "unknown, ambiguous or mismatched mandal")
    require(re.fullmatch(r"[1-9][0-9]{0,8}", row["fieldCount"]) and int(row["fieldCount"]) >= 2,
            "expected a multiple-field aggregate")
    row["fieldCount"] = int(row["fieldCount"])
    quantity = "bookedAreaHa" if kind == "crop_booking" else "deliveredVolumeM3"
    require(re.fullmatch(r"(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?", row[quantity]),
            "expected nonnegative decimal quantity")
    row[quantity] = float(row[quantity])
    if kind == "canal_delivery":
        require(code(row["canalId"]) and code(row["commandAreaId"]), "missing canal or command-area ID")
        return

    require(row[quantity] > 0 and code(row["cropCode"]), "invalid booking area or crop code")
    require(row["season"] in ("kharif", "rabi", "summer") and re.fullmatch(r"[0-9]{4}", row["seasonYear"])
            and end.year - 1 <= int(row["seasonYear"]) <= end.year, "invalid season or start year")
    if row["sowingStart"] or row["sowingEnd"]:
        require(start <= day(row["sowingStart"]) <= day(row["sowingEnd"]) <= end, "invalid sowing window")
    if row["observedStage"] or row["stageObservedOn"]:
        require(not re.search(r"proxy|model|estimat|scenario|predict|assum", row["observedStage"], re.I),
                "stage must be observed")
        require(code(row["observedStage"]) and start <= day(row["stageObservedOn"]) <= end,
                "invalid stage observation")
        require(not row["sowingEnd"] or row["sowingEnd"] <= row["stageObservedOn"], "stage precedes sowing")
    for key in OPTIONAL:
        row[key] = row[key] or None


def load_export(kind, directory, context, now):
    """Read each input once. A separate department control record protects against truncated drops."""
    meta = json.loads((directory / f"{kind}.json").read_bytes(), object_pairs_hook=unique_object)
    raw = (directory / f"{kind}.csv").read_bytes()
    start, end = validate_manifest(kind, meta, raw, now)
    pairs = mandal_pairs(context)
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = COLUMNS[kind]
    require(next(reader, []) == list(columns), "wrong CSV header, extra or missing fields")
    rows = {}
    for line, values in enumerate(reader, 2):
        require(len(values) == len(columns), f"row {line} has wrong width")
        row = dict(zip(columns, values))
        try:
            require(all(meta["sourceFields"][k] is not None or not v for k, v in row.items()),
                    "value without source field")
            validate_row(kind, row, pairs, start, end)
            key = aggregate_key(kind, row)
            require(key not in rows, "duplicate aggregate")
        except InvalidExport as exc:
            raise InvalidExport(f"row {line}: {exc}") from None
        rows[key] = row
    require(len(rows) == meta["rowCount"], "row count mismatch")
    return {"contractVersion": VERSION, "kind": kind, "importedAt": now.isoformat(timespec="seconds"),
            "provenance": meta, "rows": [rows[key] for key in sorted(rows)]}


def check_update(previous, incoming):
    """Return False for identical replay. Reject regressions before touching the last good file."""
    old, new = previous["provenance"], incoming["provenance"]
    require(previous["contractVersion"] == VERSION and previous["kind"] == incoming["kind"]
            and len(previous["rows"]) == old["rowCount"], "invalid previous snapshot")
    if old == new and previous["rows"] == incoming["rows"]:
        return False
    require(old["exportId"] != new["exportId"], "changed export under same ID")
    require(day(new["periodEnd"]) >= day(old["periodEnd"])
            and timestamp(new["availableAt"]) > timestamp(old["availableAt"]), "older or conflicting export")
    if incoming["kind"] == "canal_delivery":
        require(new["periodStart"] > old["periodEnd"] or
                (new["periodStart"], new["periodEnd"]) == (old["periodStart"], old["periodEnd"]),
                "overlapping delivery periods")
    if new["periodEnd"] == old["periodEnd"]:
        require(new["periodStart"] == old["periodStart"], "changed period for revision")
        kind = incoming["kind"]
        current = {aggregate_key(kind, row) for row in incoming["rows"]}
        require(all(aggregate_key(kind, row) in current for row in previous["rows"]),
                "revision omits previously covered aggregates")
    return True


def refresh(kind, directory, output=OUTPUT, context=CONTEXT):
    """Single writer per feed. Publish a validated snapshot with provenance in one atomic replace."""
    target = output / f"{kind}.json"
    now = datetime.now(UTC)
    snapshot = load_export(kind, Path(directory), context, now)
    if target.exists():
        previous = json.loads(target.read_bytes(), object_pairs_hook=unique_object)
        if not check_update(previous, snapshot):
            return "unchanged"
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=output, mode="w", encoding="utf-8", delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            json.dump(snapshot, handle, allow_nan=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return "imported"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for kind in FEEDS:
        env = f"AP_{kind.upper()}_DIR"
        parser.add_argument("--" + kind.replace("_", "-") + "-dir", dest=kind, default=os.getenv(env),
                            help=f"authorized local export directory (or {env})")
    args = vars(parser.parse_args(argv))
    failed = False
    for kind, directory in args.items():
        if not directory:
            print(f"{kind}: not configured")
            continue
        try:
            print(f"{kind}: {refresh(kind, directory)}")
        except (OSError, ValueError, csv.Error, KeyError, TypeError, OverflowError, RecursionError) as exc:
            reason = str(exc) if isinstance(exc, InvalidExport) else type(exc).__name__
            print(f"{kind}: rejected ({reason}), output left unchanged", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
