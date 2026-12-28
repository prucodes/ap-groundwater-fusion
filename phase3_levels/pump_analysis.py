"""Research-only pressure diagnostics. No groundwater volume or operational prediction."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pump_power
import pump_satellite as sat

DATA = sat.DATA
LEVELS = sat.HERE / "data"
FOCUS = [351, 353, 357, 372]
SITES = ["boundary", "label", "lat", "lon"]


def residual(et, rain, capacity, effective=1.0):
    """Simple monthly stress test. Unknown storage stays unknown until the uncertainty washes out."""
    lo, hi = 0.0, capacity
    result = []
    for e, p in zip(et, rain, strict=True):
        if not np.isfinite(e) or not np.isfinite(p) or p < 0 or e < 0:
            lo, hi = 0.0, capacity
            result.append(np.nan)
            continue
        a, b = lo + effective * p - e, hi + effective * p - e
        result.append(max(0.0, -a) if abs(min(0.0, a) - min(0.0, b)) < 1e-7 else np.nan)
        lo, hi = np.clip([a, b], 0.0, capacity)
    return np.array(result)


def satellites(cutoff):
    versions = []
    for v in sat.all_versions():
        r = v["receipt"]
        seen = dt.datetime.fromisoformat(r["retrieved"])
        if seen <= cutoff:
            versions.append((seen, r["month"], v))
    current = {m: v for _, m, v in sorted(versions, key=lambda k: k[0])}
    return pd.DataFrame(
        [
            dict(
                month=m,
                satellite_seen=v["receipt"]["retrieved"],
                generation=v["receipt"]["generation"],
                **row,
            )
            for m, v in sorted(current.items())
            for row in v["rows"]
        ]
    )


def study_panel(cutoff):
    weather = pd.read_csv(LEVELS / "mandal_rain_history_chirps.csv").rename(
        columns={"date": "month", "boundary_index": "boundary"}
    )
    # Refiling in 6804902 changed the district label only. Require identical rings.
    rings = json.loads(
        (sat.HERE.parent / "app/data/ap_map_geometry.json").read_bytes()
    )["mandals"][494]["rings"]
    if (
        sat.digest(json.dumps(rings, separators=(",", ":")).encode())
        != "cf37c3260dd1fc52630cf0e6de763ecaf580767f6f72f81f4d8a3927f4d1a034"
    ):
        raise ValueError("Gudur outline changed")
    old = (
        weather.boundary.eq(494)
        & weather.mandal.eq("GUDUR")
        & weather.district.eq("KRISHNA")
        & weather.month.le("2026-09")
    )
    weather.loc[old, "district"] = "KURNOOL"
    obs = satellites(cutoff)
    if obs.empty:
        raise ValueError("No observed satellite vintage at cutoff")
    months = pd.period_range(obs.month.min(), obs.month.max(), freq="M").astype(str)
    regions = sat.cohort()[["boundary", "mandal", "district"]]
    panel = regions.merge(pd.DataFrame({"month": months}), how="cross")
    panel = panel.merge(obs, on=["boundary", "month"], how="left", validate="1:1")
    panel = panel.merge(
        weather[["boundary", "mandal", "district", "month", "rain_mm"]],
        on=["boundary", "mandal", "district", "month"],
        how="left",
        validate="1:1",
    )
    panel["contrast_mm"] = panel.irrigated_mm - panel.rainfed_mm
    panel["pure_contrast_mm"] = panel.pure_irrigated_mm - panel.pure_rainfed_mm
    groups = []
    for _, g in panel.groupby("boundary"):
        g = g.sort_values("month").copy()
        for label, col, cap, eff in [
            ("gap_mm", "irrigated_mm", 50, 1.0),
            ("no_storage_mm", "irrigated_mm", 0, 1.0),
            ("more_storage_mm", "irrigated_mm", 100, 1.0),
            ("less_rain_mm", "irrigated_mm", 50, 0.75),
            ("outside_mm", "outside_command_mm", 50, 1.0),
            ("pure_mm", "pure_irrigated_mm", 50, 1.0),
        ]:
            g[label] = residual(g[col], g.rain_mm, cap, eff)
        for v in [
            "gap_mm",
            "irrigated_mm",
            "rain_mm",
            "contrast_mm",
            "no_storage_mm",
            "more_storage_mm",
            "less_rain_mm",
            "outside_mm",
            "pure_mm",
        ]:
            g[v + "_yoy"] = g[v] - g[v].shift(12)
        groups.append(g)
    return pd.concat(groups, ignore_index=True)


def levels():
    """Comparisons use identical sites only, including the held well exclusions."""
    sites = pd.read_csv(LEVELS / "source_evidence/study/cg_links.csv")
    matched = sites[
        sites.supported_depth_m.notna() & sites.boundary.isin(sat.cohort().boundary)
    ].copy()
    obs = pd.read_csv(LEVELS / "local_study/cg_months.csv.gz")
    x = obs[obs.ok & obs.distance_m.gt(250)][
        SITES + ["month", "median_m", "n", "flat"]
    ].merge(
        matched[SITES + ["station_code", "supported_depth_m"]], on=SITES, validate="m:1"
    )
    x = x[x.median_m.le(x.supported_depth_m)].copy()
    if x.duplicated(["station_code", "month"]).any():
        raise ValueError("Station-month conflict")
    x["repeat_hold"] = x["flat"].ge(0.5 * x.n)
    return x


def screened(x):
    """Any repeated-value hold removes both differences that touch the month."""
    return x.loc[~x.repeat_hold].copy()


def differences(x, interval=1):
    prior = (
        x[["station_code", "month", "median_m"]]
        .rename(columns={"median_m": "earlier_m"})
        .copy()
    )
    prior["month"] = (pd.PeriodIndex(prior.month, freq="M") + interval).astype(str)
    paired = x.merge(prior, on=["station_code", "month"], validate="1:1")
    paired["decline_m"] = paired.median_m - paired.earlier_m
    return paired


def electricity(cutoff):
    frame = pump_power.with_scans()
    frame = frame[pd.to_datetime(frame.receipt, utc=True) <= cutoff]
    core, stable = pump_power.stable_panel(frame)
    prev = (
        stable[["boundary", "month", "ag_kwh_per_service"]]
        .rename(columns={"ag_kwh_per_service": "prior_power"})
        .copy()
    )
    prev["month"] = (pd.PeriodIndex(prev.month, freq="M") + 12).astype(str)
    stable = stable.merge(prev, on=["boundary", "month"], how="left", validate="1:1")
    stable["power_yoy"] = stable.ag_kwh_per_service - stable.prior_power
    return core, stable


def paired_panel(cutoff):
    p = study_panel(cutoff)
    d = differences(levels())
    change = d.groupby(["boundary", "month"], as_index=False).agg(
        decline_m=("decline_m", "median"), sites=("station_code", "size")
    )
    core, energy = electricity(cutoff)
    for v in (change, energy):
        p = p.merge(v, on=["boundary", "month"], how="left", validate="1:1")
    return p, core


def corr(a, b):
    if min(a.nunique(), b.nunique()) < 2 or len(a) < 4:
        return None
    return round(float(a.rank().corr(b.rank())), 4)


def metric(x, cause, target):
    v = x[["boundary", "month", cause, target]].dropna().copy()
    raw = corr(v[cause], v[target])
    local = v.groupby("month")[cause].transform("count") >= 3
    y = v.loc[local].copy()
    for key in [cause, target]:
        y[key] = y[key] - y.groupby("month")[key].transform("mean")
    leave = []
    for t in y.month.unique():
        rest = y[y.month != t]
        c = corr(rest[cause], rest[target])
        if c is not None:
            leave.append(c)
    return {
        "signal": cause,
        "outcome": target,
        "rows": len(v),
        "mandals": v.boundary.nunique(),
        "months": v.month.nunique(),
        "pooled_rho": raw,
        "within_month_rows": len(y),
        "within_month_rho": corr(y[cause], y[target]),
        "leave_month_out_min": min(leave, default=None),
        "leave_month_out_max": max(leave, default=None),
    }


def evaluate(panel):
    result = []
    for key, x in [("all", panel), ("four", panel[panel.boundary.isin(FOCUS)])]:
        for cause in [
            "gap_mm",
            "contrast_mm",
            "pure_contrast_mm",
            "no_storage_mm",
            "more_storage_mm",
            "less_rain_mm",
            "outside_mm",
            "pure_mm",
            "ag_kwh_per_service",
        ]:
            for target in ["decline_m", "ag_kwh_per_service"]:
                if cause != target:
                    result.append(dict(sample=key, **metric(x, cause, target)))
        for cause in [
            "gap_mm_yoy",
            "contrast_mm_yoy",
            "no_storage_mm_yoy",
            "less_rain_mm_yoy",
        ]:
            result.append(dict(sample=key, **metric(x, cause, "power_yoy")))
    return pd.DataFrame(result)


def matched_controls(panel):
    # Compare independent inputs on identical intersections only. Ranks refer to
    # geography in one month. Three eligible areas are required for every comparison.
    rows = []
    detail = []
    for label, part in [("all", panel), ("four", panel[panel.boundary.isin(FOCUS)])]:
        x = part.dropna(
            subset=[
                "ag_kwh_per_service",
                "gap_mm",
                "contrast_mm",
                "rain_mm",
                "decline_m",
            ]
        ).copy()
        x = x[x.groupby("month").boundary.transform("size") >= 3].copy()
        x["dry"] = -x.rain_mm
        cols = ["ag_kwh_per_service", "gap_mm", "dry", "contrast_mm", "decline_m"]
        for col in cols:
            r = x.groupby("month")[col].rank(pct=True)
            x["r_" + col] = r - r.groupby(x.month).transform("mean")
        x["r_equal"] = x[["r_gap_mm", "r_ag_kwh_per_service", "r_contrast_mm"]].mean(
            axis=1
        )
        for key in cols[:-1] + ["equal"]:
            a = x["r_" + key]
            b = x.r_decline_m
            y = (
                x.assign(product=a * b, left=a * a, right=b * b)
                .groupby("month")[["product", "left", "right"]]
                .sum()
            )

            def statistic(q):
                total = q.sum()
                denom = np.sqrt(total.left * total.right)
                return float(total["product"] / denom) if denom > 0 else None

            values = [statistic(y.drop(index=m)) for m in y.index]
            values = [v for v in values if v is not None]
            rows.append(
                {
                    "sample": label,
                    "signal": key,
                    "rows": len(x),
                    "months": len(y),
                    "mandals": x.boundary.nunique(),
                    "same_month_rank_agreement": statistic(y),
                    "omit_one_month_low": min(values, default=None),
                    "omit_one_month_high": max(values, default=None),
                }
            )
        detail.append(
            x[["month", "mandal", "boundary"] + cols + ["r_equal"]].assign(sample=label)
        )
    return pd.DataFrame(rows), pd.concat(detail, ignore_index=True)


def retrospective():
    folder = DATA / "study"
    folder.mkdir(exist_ok=True)
    cutoff = dt.datetime.now(dt.UTC)
    x, core = paired_panel(cutoff)
    x = x[x.month.between("2020-01", "2026-11")].copy()
    well = differences(levels())
    focus = well[well.boundary.isin(FOCUS) & well.month.between("2026-05", "2026-08")]
    metrics = evaluate(x)
    receipts = pd.DataFrame([v["receipt"] for v in sat.all_versions()])
    matched, intersection = matched_controls(x)
    all_sites = levels()
    holds = all_sites.loc[all_sites.repeat_hold & all_sites.month.le("2026-11")].copy()
    clean = differences(screened(all_sites))
    clean_change = clean.groupby(["boundary", "month"], as_index=False).agg(
        decline_m=("decline_m", "median"), sites=("station_code", "size")
    )
    qualified = x.drop(columns=["decline_m", "sites"]).merge(
        clean_change, on=["boundary", "month"], how="left", validate="1:1"
    )
    sensitivity, _ = matched_controls(qualified)
    clean_check = evaluate(qualified)
    # The study start removes the spin-up year. Its non-contiguous index is not a join key.
    x = x.merge(
        clean_change.rename(
            columns={"decline_m": "screened_decline_m", "sites": "screened_sites"}
        ),
        on=["boundary", "month"],
        how="left",
        validate="1:1",
    )
    evidence = all_sites[all_sites.month.le("2026-11")].copy()
    for table, name in [
        (matched, "comparison"),
        (sensitivity, "sensitivity"),
        (holds, "repetition_holds"),
        (clean_check, "screened_checks"),
        (intersection, "comparison_rows"),
        (evidence, "site_months"),
        (x, "monthly"),
        (core, "stable_feeders"),
        (metrics, "checks"),
        (focus, "focus_wells"),
        (receipts, "satellite_receipts"),
    ]:
        table.to_csv(folder / (name + ".csv"), index=False, float_format="%.6f")
    print(
        metrics[
            (metrics["sample"] == "all")
            & metrics.signal.isin(
                ["gap_mm", "contrast_mm", "ag_kwh_per_service", "gap_mm_yoy"]
            )
        ].to_string(index=False)
    )


if __name__ == "__main__":
    retrospective()
