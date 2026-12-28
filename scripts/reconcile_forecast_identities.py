"""Rebuild the identity index for immutable forecasts that predate source IDs.

Run from a full checkout. The weekly job only needs the checked-in index.
Use the original release's source membership AND its forecast tuple, never
today's district name, a fuzzy place match, or a subsequent observed value.
"""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "phase3_levels/data"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def identify(week, records, bundle):
    candidates = defaultdict(list)
    for f in bundle["forecasts"]:
        key = tuple(f[k] for k in ("originPeriod", "targetPeriod", "value", "lower", "upper"))
        candidates[key].append(f["sourceSeriesId"])
    joins = {r["identity"]["mandalId"]: r["identity"]["joinedSourceSeriesIds"] for r in records}
    result = {}
    for mid, values in week["forecasts"].items():
        matches = [s for s in candidates[tuple(values)] if s in joins[mid]]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous or missing source for {mid} on {week['issued']}")
        result[mid] = matches[0]
    if len(set(result.values())) != len(result):
        raise ValueError("Multiple predictions for one source in the same week")
    return result


def main():
    index, previous = {}, {}
    for path in sorted((DATA / "forecast_ledger").glob("*.json")):
        data = path.read_bytes()
        week = json.loads(data)
        if "sourceIds" in week:
            continue
        commit = (week["source"].split()[1].rstrip(",") if week["source"].startswith("git ")
                  else git("log", "--diff-filter=A", "-1", "--format=%H", "--", str(path.relative_to(ROOT))))
        if not commit:
            raise ValueError("Missing history for " + path.name)
        commit = git("rev-parse", commit)
        records = json.loads(git("show", commit + ":app/data/mandal_groundwater_records_v2.json"))
        bundle = json.loads(git("show", commit + ":phase3_levels/outputs/mandal_forecast_3m.json"))
        if week["model"] != bundle["modelVersion"]:
            raise ValueError("Wrong model on " + path.name)
        ids = identify(week, records["records"], bundle)
        # Store only changed mappings. The first week supplies the initial map.
        index[week["issued"]] = dict(commit=commit, sha256=sha256(data).hexdigest(),
                                    changes={k: v for k, v in ids.items() if previous.get(k) != v})
        previous.update(ids)
    (DATA / "forecast_ledger_identity.json").write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    print(f"Reconciled {len(index)} historical releases")


if __name__ == "__main__":
    main()
