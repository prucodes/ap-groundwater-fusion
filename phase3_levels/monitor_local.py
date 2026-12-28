"""Freeze research calls once per cutoff. Never read them into the public forecast."""

from datetime import datetime, timezone
import json
import hashlib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from local_forecast import (
    DATA,
    period,
    observations,
    history,
    window,
    fit_window,
    summarize,
    check_identity,
)
from local_transfer import state

VERSION = "local-1"
FIELDS = [
    "boundary",
    "site",
    "origin",
    "target",
    "trained_to",
    "start",
    "depth",
    "estimate",
    "predicted_m",
    "lower_m",
    "upper_m",
    "risk",
    "seen",
    "dominant",
    "rock_share",
]


def month(t):
    return str(pd.Period(ordinal=int(t), freq="M"))


def issue(frame, kind, lead, today, folder):
    current = period(today[:7])
    cut = current - 1
    path = folder / f"{VERSION}-{kind}-{month(cut)}-{lead}.csv"
    if path.exists() or not frame.origin.eq(cut).any():
        return
    # Never backfill a missed forecast from revised history. No target-month data are predictors.
    x = window(frame[frame.origin <= cut], lead)
    z = fit_window(x, cut, recent=kind == "cg_recent")
    z["last_week"] = z.seen + z.terminal.fillna(0) if kind == "cg_recent" else np.nan
    out = z[FIELDS + (["last_week"] if kind == "cg_recent" else [])].copy()
    out.insert(0, "network", kind)
    out.insert(1, "issued", today)
    out.insert(2, "mode", "in_month" if lead == 1 else "forecast")
    if out.target.min() < current or out.trained_to.max() > cut:
        raise ValueError("Unsafe issue")
    temp = path.with_suffix(".partial")
    out.to_csv(temp, index=False, float_format="%.10f")
    temp.replace(path)


def score(calls, frame, as_of):
    z = calls.copy()
    w = frame.set_index(["boundary", "site", "origin"]).depth

    def at(t):
        return w.reindex(pd.MultiIndex.from_arrays([z.boundary, z.site, t])).to_numpy()

    end = at(z.target)
    ok = (z.target < as_of) & np.isfinite(end)
    for step in [1, 2]:
        ok &= (z.origin + step >= z.target) | np.isfinite(at(z.origin + step))
    z["actual"] = np.where(ok, end - z.start, np.nan)
    z["observed_m"] = np.where(ok, end, np.nan)
    result = summarize(z).set_index(["boundary", "origin"])
    g = z.groupby(["boundary", "origin"])
    if "last_week" in z:
        result["last_week"] = g.last_week.median()
    result["scored_sites"] = g.actual.count()
    result["observed"] = g.actual.median()
    result["worst"] = g.actual.max()
    result["complete"] = result.scored_sites.eq(result.locations)
    result["error_m"] = (result.model - result.observed).abs().where(result.complete)
    result["network"] = calls.network.iloc[0]
    result["issued"] = calls.issued.iloc[0]
    result["mode"] = calls["mode"].iloc[0]
    result["target_month"] = month(calls.target.iloc[0])
    result["origin_month"] = month(calls.origin.iloc[0])
    return result.reset_index()


def run(today, folder=DATA):
    ids = check_identity()
    ledger = folder / "issued"
    ledger.mkdir(exist_ok=True)
    previous = folder / "status.json"
    if previous.exists():
        for name, digest in json.loads(previous.read_bytes())["archives"].items():
            path = ledger / name
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest
            ):
                raise ValueError("Missing or changed research call")
    cutoff = period(today[:7])
    status = dict(
        as_of=today,
        version=VERSION,
        research_only=True,
        latest_complete_month={},
        archives={},
    )
    records = []
    with threadpool_limits(limits=1):
        ap = observations("ap")
        frames = {
            "cg": observations("cg"),
            "state": state(),
            "deep": ap[ap.completion == "deep"],
            "shallow": ap[ap.completion == "shallow"],
        }
        frames["cg_recent"] = frames["cg"]
        for kind, x in frames.items():
            a = history(x[x.month < today[:7]])
            status["latest_complete_month"][kind] = a.month.max()
            for lead in [3, 2, 1] if kind in ("cg", "cg_recent") else [3]:
                issue(a, kind, lead, today, ledger)
            for path in sorted(ledger.glob(f"{VERSION}-{kind}-*.csv")):
                status["archives"][path.name] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                calls = pd.read_csv(path, dtype={"site": str})
                records.append(score(calls, a, cutoff))
    if not records:
        raise ValueError("No issuable observations")
    out = pd.concat(records, ignore_index=True)
    out["mandal"] = out.boundary.map(lambda i: ids[i]["mandalName"])
    out["district"] = out.boundary.map(lambda i: ids[i]["districtName"])
    out["training_through"] = out.trained_to.map(month)
    out = out.drop(columns=["origin", "trained_to"])
    status["complete"] = int(out.complete.sum())
    status["pending"] = int((out.target_month >= today[:7]).sum())
    status["incomplete"] = len(out) - status["complete"] - status["pending"]
    temp = folder / "research.partial"
    out.to_csv(temp, index=False, float_format="%.6f")
    temp.replace(folder / "research.csv")
    (folder / "status.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n"
    )
    print(out.groupby(["network", "target_month", "mode"]).size())


if __name__ == "__main__":
    run(datetime.now(timezone.utc).date().isoformat())
