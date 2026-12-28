"""Same-day project context. No downstream allocation to fields."""

import argparse
import datetime as dt
import json
from pathlib import Path

import evidence_watch as watch
import evidence_water as water
import pandas as pd
from pump_satellite import DATA

SAGAR = "NAGARJUNA SAGAR"
VEL = "PULA SUBBAIAH VELIGONDA PROJECT"
SPECS = [
    (SAGAR, "RMC"),
    (SAGAR, "LMC"),
    (VEL, "total"),
    ("GAJULADINNE PROJECT", "LMC"),
    ("GAJULADINNE PROJECT", "RMC"),
]


def read(body, day, seen):
    raw = json.loads(body)
    rows = []
    for system, outlet in SPECS:
        matches = [
            r for r in raw["major"] + raw["medium"] if r["locationName"] == system
        ]
        p = (
            ((matches[0].get("reservoirDataMap") or {}).get("current") or {})
            if len(matches) == 1
            else {}
        )
        if outlet == "total":
            value = water.number(p.get("totalOutFlow1"))
            stamp = water.number(p.get("eventGenTs"))
        else:
            splits = p.get("splitsDataMap") or {}
            values = {
                water.number(splits[k])
                for k in [outlet, system + "-" + outlet]
                if k in splits
            }
            value = next(iter(values)) if len(values) == 1 else None
            stamp = water.number(p.get("splitsEventGenTS"))
        ts = dt.datetime.fromtimestamp(stamp / 1000, water.IST) if stamp else None
        status = (
            "missing"
            if value is None
            else "date_held"
            if not ts or ts.date() != day or ts > seen
            else "reported"
        )
        rows.append(
            {
                "date": day.isoformat(),
                "system": system,
                "outlet": outlet,
                "observed_ist": ts.isoformat() if ts else None,
                "status": status,
                "cusecs": value if status == "reported" else None,
                "received_utc": seen.isoformat(),
                "source_sha256": watch.sha(body),
            }
        )
    return rows


def collect(folders=None):
    today = dt.datetime.now(water.IST).date()
    if folders:
        days = [d.date() for d in pd.date_range("2026-05-01", "2026-12-28")]
    else:
        days = [today - dt.timedelta(days=1), today]
    rows = []
    for day in days:
        if folders:
            paths = [folder / day.strftime("ap%Y%m%d") for folder in folders]
            f = next((x for x in paths if x.is_file()), None)
            if not f:
                continue
            meta = json.loads(Path(str(f) + ".json").read_bytes())
            body = f.read_bytes()
            if (
                meta["url"] != water.AP
                or len(body) != meta["bytes"]
                or meta["status"] != 200
            ):
                raise ValueError("Check water receipt")
            received = dt.datetime.fromisoformat(meta["retrieved"])
        else:
            body, received, _ = watch.download(water.AP, water.ap_request(day))
        rows.extend(read(body, day, received))
    directory = DATA / "canals"
    directory.mkdir(exist_ok=True)
    name = directory / ("study.csv" if folders else today.isoformat() + ".csv")
    if not name.exists():
        pd.DataFrame(rows).to_csv(name, mode="x", index=False)


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--archives", type=Path, nargs="+")
    options.add_argument("--online", action="store_true")
    args = options.parse_args()
    if args.online or args.archives:
        collect(args.archives)
