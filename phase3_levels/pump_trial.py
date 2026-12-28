"""Freeze prospective proxy checks separately from all published and parallel forecasts."""

import datetime as dt
import json
import re
from urllib.parse import unquote

import evidence_watch as watch
import evidence_water as water
import pandas as pd
import pump_analysis as study
import pump_satellite as sat

ROOT = sat.DATA / "prospective"


def lock(path, obj):
    # Never overwrite an issued input or a completed pair.
    raw = watch.serial(obj)
    with path.open("xb") as stream:
        stream.write(watch.serial({"sha256": watch.sha(raw), "value": obj}) + b"\n")


def checked(path):
    record = json.loads(path.read_bytes())
    if watch.sha(watch.serial(record["value"])) != record["sha256"]:
        raise ValueError("Changed prospective record")
    return record["value"]


def calendar(at):
    if at.tzinfo is None:
        raise ValueError("UTC offset required")
    return pd.Period(at.astimezone(water.IST).strftime("%Y-%m"), freq="M")


def power_already_listed(month, cutoff):
    # Any earlier listing disqualifies the contemporaneous electricity test.
    # Require a recent successful central utility listing before declaring absence.
    recent = None
    indian = cutoff.astimezone(water.IST)
    fy = indian.year - int(indian.month < 4)
    current = f"index/central-fy{fy % 100}"
    for check in watch.history(watch.STORE):
        at = dt.datetime.fromisoformat(check["seen_utc"])
        if at > cutoff or not check["key"].startswith("index/central-"):
            continue
        if check["key"] == current:
            recent = at if check["status"] != "failed" else None
        if check["status"] == "failed":
            continue
        for link in watch.read_object(watch.STORE, check["object"]):
            name = unquote(link.split("/")[-1]).casefold()
            d = dt.date.fromisoformat(month + "-01")
            if re.search(
                d.strftime("%b").lower()
                + r"[a-z]*[-_ ]+(?:20)?"
                + d.strftime("%y")
                + r"\b",
                name,
            ):
                return True
    return not recent or cutoff - recent > dt.timedelta(days=2)


def plan(panel, levels, at, listed):
    current = calendar(at)
    observed = panel.loc[
        (panel.month < str(current))
        & panel.rain_mm.notna()
        & panel.irrigated_mm.notna()
    ]
    if observed.empty:
        return None
    month = observed.month.max()
    if month != str(current - 1):
        return None
    focus = panel[panel.month == month].sort_values("boundary")
    # Only late-arriving reports may act as future comparisons.
    power_held = listed(month, at) or any((sat.DATA / "power").glob(month + "-*.json"))
    sites = (
        levels[levels.month == month]
        .groupby("boundary")
        .station_code.agg(lambda x: sorted(x))
    )
    payload = []
    for r in focus.itertuples():
        codes = sites.get(r.boundary, [])
        ok = pd.notna(r.gap_mm_yoy) and pd.notna(r.rain_mm_yoy)
        prior = r.prior_power
        if not pd.notna(prior):
            ref = panel[
                panel.boundary.eq(r.boundary) & panel.month.eq(str(current - 13))
            ]
            prior = ref.ag_kwh_per_service.iloc[0] if len(ref) == 1 else None
        payload.append(
            {
                "boundary": r.boundary,
                "mandal": r.mandal,
                "station_codes": codes,
                "signal": float(r.gap_mm_yoy) if ok else None,
                "rain_only": float(-r.rain_mm_yoy) if ok else None,
                "contrast": float(r.contrast_mm_yoy)
                if pd.notna(r.contrast_mm_yoy)
                else None,
                "power_reference": float(prior)
                if ok and not power_held and pd.notna(prior)
                else None,
                "satellite_generation": str(r.generation),
                "satellite_seen": r.satellite_seen,
            }
        )
    if not any(r["signal"] is not None for r in payload):
        return None
    return {
        "issued_utc": at.isoformat(),
        "month": month,
        "well_target": str(current + 1),
        "records": payload,
        "scope": "research_only",
        "volume_status": "no_metered_target",
        "rain_sha256": sat.digest(
            (study.LEVELS / "mandal_rain_history_chirps.csv").read_bytes()
        ),
        "well_sha256": sat.digest(
            (study.LEVELS / "local_study/cg_months.csv.gz").read_bytes()
        ),
    }


def score(issue, power, changes, at, folder):
    issuance = dt.datetime.fromisoformat(issue["issued_utc"])
    if at <= issuance:
        return
    m = issue["month"]
    target = issue["well_target"]
    if calendar(issuance) + 1 != pd.Period(target, freq="M"):
        raise ValueError("Invalid verification month")
    eligible = at.astimezone(water.IST).date() >= (
        pd.Period(target, "M") + 1
    ).start_time.date() + dt.timedelta(days=14)
    for r in issue["records"]:
        b = r["boundary"]
        if r["signal"] is None:
            continue
        outcomes = []
        if eligible and r["station_codes"]:
            x = changes[
                changes.month.eq(target)
                & changes.boundary.eq(b)
                & changes.station_code.isin(r["station_codes"])
            ]
            if sorted(x.station_code) == r["station_codes"]:
                outcomes.append(("well", float(x.decline_m.median())))
        if r["power_reference"] is not None:
            y = power[
                power.month.eq(m)
                & power.boundary.eq(b)
                & power.ag_kwh_per_service.notna()
            ]
            if len(y) == 1:
                ts = dt.datetime.fromisoformat(y.iloc[0].power_recorded_utc)
                if issuance < ts <= at:
                    outcomes.append(
                        (
                            "energy",
                            float(y.iloc[0].ag_kwh_per_service - r["power_reference"]),
                        )
                    )
        for key, value in outcomes:
            path = folder / f"{m}-{b}-{key}.json"
            if not path.exists():
                lock(
                    path,
                    {
                        "issued": issuance.isoformat(),
                        "scored": at.isoformat(),
                        "month": m,
                        "boundary": b,
                        "kind": key,
                        "value": value,
                        "signal": r["signal"],
                        "rain_only": r["rain_only"],
                        "contrast": r["contrast"],
                        "source": sat.digest(
                            (study.LEVELS / "local_study/cg_months.csv.gz").read_bytes()
                        )
                        if key == "well"
                        else y.iloc[0].power_recorded_utc,
                    },
                )


def add_comparison(issue, panel, at, folder):
    """Freeze the most recently available comparable power change and command sensitivity."""
    m = issue["month"]
    file = folder / (m + ".json")
    if file.exists():
        return checked(file)
    if calendar(at) != pd.Period(m, "M") + 1:
        return None
    sample = []
    for r in issue["records"]:
        if r["signal"] is None or not r["station_codes"]:
            continue
        history = panel[
            panel.boundary.eq(r["boundary"]) & (panel.month <= m)
        ].sort_values("month")
        ref = history[history.month.eq(m)].iloc[0]
        # Pin to the same satellite version and weather as the primary record.
        if (
            str(ref.generation) != r["satellite_generation"]
            or not pd.notna(ref.gap_mm_yoy)
            or abs(ref.gap_mm_yoy - r["signal"]) > 1e-6
        ):
            continue
        eligible = history[
            (history.month >= str(pd.Period(m, "M") - 2)) & history.power_yoy.notna()
        ]
        curr = eligible.iloc[-1] if len(eligible) else None
        sample.append(
            {
                "boundary": r["boundary"],
                "power_period": curr.month if curr is not None else None,
                "power_seen": curr.power_recorded_utc if curr is not None else None,
                "recent_power": float(curr.power_yoy) if curr is not None else None,
                "outside": float(ref.outside_mm_yoy)
                if pd.notna(ref.outside_mm_yoy)
                else None,
                "signal": r["signal"],
                "contrast": r["contrast"],
            }
        )
    frame = pd.DataFrame(sample)
    if len(frame):
        joint = frame.dropna(subset=["recent_power", "signal", "contrast"]).copy()
        # Each power comparison uses the same reference period for all participating areas.
        for _, common in joint.groupby("power_period"):
            if len(common) < 4:
                continue
            avg = (
                common[["recent_power", "signal", "contrast"]]
                .rank(pct=True)
                .mean(axis=1)
            )
            for i, rank in avg.items():
                sample[i]["combined"] = float(rank)
    obj = {"month": m, "locked_utc": at.isoformat(), "rows": sample}
    lock(file, obj)
    return obj


def comparisons(supplement, values):
    if not supplement or len(values) < 4 or not supplement["rows"]:
        return {}
    x = pd.DataFrame(values)[["boundary", "value"]].merge(
        pd.DataFrame(supplement["rows"]), on="boundary", validate="1:1"
    )
    out = {}
    for column in ["outside", "combined"]:
        if column not in x:
            continue
        z = x.dropna(subset=[column])
        if len(z) < 4:
            continue
        out[column + "_n"] = len(z)
        out[column + "_rho"] = study.corr(z[column], z.value)
        if column == "combined":
            out["same_sample_power_rho"] = study.corr(z.recent_power, z.value)
    return out


def run():
    at = dt.datetime.now(dt.UTC)
    issues = ROOT / "issues"
    pairs = ROOT / "pairs"
    extra = ROOT / "context"
    for f in (issues, pairs, extra):
        f.mkdir(parents=True, exist_ok=True)
    panel = study.study_panel(at)
    levels = study.screened(study.levels())
    _, power = study.electricity(at)
    panel = panel.merge(power, on=["month", "boundary"], how="left", validate="1:1")
    call = plan(panel, levels, at, power_already_listed)
    if call:
        path = issues / (call["month"] + ".json")
        if not path.exists():
            lock(path, call)
    changes = study.differences(levels)
    status = []
    for p in sorted(issues.glob("*.json")):
        record = checked(p)
        additional = add_comparison(record, panel, at, extra)
        score(record, power, changes, at, pairs)
        for kind in ["well", "energy"]:
            values = [
                checked(f) for f in sorted(pairs.glob(p.stem + "-*-" + kind + ".json"))
            ]
            planned = sum(
                r["signal"] is not None
                and (
                    bool(r["station_codes"])
                    if kind == "well"
                    else r["power_reference"] is not None
                )
                for r in record["records"]
            )
            item = {
                "input_month": record["month"],
                "target_month": record["well_target"]
                if kind == "well"
                else record["month"],
                "kind": kind,
                "planned": planned,
                "scored": len(values),
                "pending": planned - len(values),
            }
            for key in ("signal", "rain_only", "contrast"):
                v = pd.DataFrame(values)
                item[key + "_rho"] = (
                    study.corr(v[key].dropna(), v.loc[v[key].notna(), "value"])
                    if len(v) >= 4
                    else None
                )
            if kind == "well":
                item.update(comparisons(additional, values))
            status.append(item)
    (ROOT / "status.json").write_text(
        json.dumps(status, allow_nan=False, indent=2) + "\n"
    )
    print("Prospective checks", status[-2:])


if __name__ == "__main__":
    run()
