"""Reproduce the fixed 308, 33 misses and matched AP depth experiment offline."""

import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from local_forecast import (
    DATA,
    HERE,
    BKEY,
    period,
    history,
    observations,
    window,
    fit_window,
    summarize,
    truth,
    check_identity,
)


def measure(y, pred, alarm=None):
    event = y.round(6) >= 2
    alert = pred.round(6) >= 2 if alarm is None else alarm
    return dict(
        n=len(y),
        mae=(y - pred).abs().mean(),
        bias=(pred - y).mean(),
        events=int(event.sum()),
        flags=int(alert.sum()),
        hits=int((event & alert).sum()),
        false=int((~event & alert).sum()),
        missed=int((event & ~alert).sum()),
    )


def compare(f, key):
    y = f.cgwb_change_m
    pred = f[key] if key != "hold" else pd.Series(0.0, index=f.index)
    return measure(y, pred)


def save(a, path):
    a.to_csv(path, index=False, float_format="%.6f")


def backtest(x, lead, years, completion, folder):
    a = window(x[x.completion == completion], lead)
    predictions = []
    for y in years:
        cutoff = period(f"{y}-08") - lead
        z = fit_window(a, cutoff, ablate=True)
        z["year"] = y
        predictions.append(z)
    z = pd.concat(predictions, ignore_index=True)
    out = summarize(z).merge(truth(z), on=BKEY, validate="1:1")
    out["year"] = out.origin // 12 + 1970
    label = f"{completion}-{8 - lead:02}"
    save(out, folder / (label + ".csv"))
    cols = [
        "year",
        "boundary",
        "site",
        "start",
        "depth",
        "estimate",
        "risk",
        "predicted_m",
        "lower_m",
        "upper_m",
        "actual",
        "observed_m",
        "trained_to",
    ]
    save(z[cols], folder / (label + "-wells.csv"))
    valid = z[z.actual.notna()].copy()
    hit = valid.observed_m.between(valid.lower_m, valid.upper_m)
    for name, group in [
        ("all", out[out.observed.notna()]),
        ("mapped rock", out[(out.rock_share >= 0.5) & out.observed.notna()]),
    ]:
        print(
            label,
            name,
            "n",
            len(group),
            "MAE hold, carry, no map, map",
            round(group.observed.abs().mean(), 3),
            *[
                round((group.observed - group[c]).abs().mean(), 3)
                for c in ["carry", "without_map", "model"]
            ],
            flush=True,
        )
    print(
        "site coverage",
        len(valid),
        round(hit.mean(), 3),
        "width",
        round((valid.upper_m - valid.lower_m).mean(), 3),
        flush=True,
    )
    return out


def fixed_results(folder):
    x = history(observations("cg"))
    f = pd.read_csv(DATA / "fixed.csv")
    keys = ["boundary", "year"]
    for lead in (3, 2, 1):
        out = backtest(x, lead, [2024, 2025, 2026], "unknown", folder)
        name = {1: "jul", 2: "jun", 3: "may"}[lead]
        if lead == 3:
            if not np.all(f.sites >= 1):
                raise ValueError("Bad benchmark")
        keep = [
            "model",
            "carry",
            "alert",
            "peak_site_risk",
            "median_site_risk",
            "locations",
            "without_map",
            "lower_m",
            "upper_m",
            "typical_m",
        ]
        if lead == 3:
            keep += ["dominant", "rock_share", "worst", "low_obs", "high_obs"]
        joined = f.merge(
            out[keys + keep + ["observed", "n"]], on=keys, how="left", validate="1:1"
        )
        if (
            len(joined) != 308
            or not np.allclose(
                joined.cgwb_change_m, joined.observed, atol=0.000001, rtol=0
            )
            or not joined.sites.eq(joined.n).all()
        ):
            raise ValueError("Benchmark labels or observation membership changed")
        f = joined.drop(columns=["observed", "n"]).rename(
            columns={
                k: name + "_" + k
                for k in keep
                if k not in ["dominant", "rock_share", "worst", "low_obs", "high_obs"]
            }
        )
    f["event"] = f.cgwb_change_m.round(6) >= 2
    if f.event.sum() != 33 or (f.event & (f.parallel_change_m.round(6) >= 2)).any():
        raise ValueError("Benchmark changed")
    save(f, folder / "matched.csv")
    save(
        f[f.event].sort_values("cgwb_change_m", ascending=False),
        folder / "misses33.csv",
    )
    rows = []
    for group, d in [
        ("all", f),
        ("original hard rock", f[f.aquifer_type == "hard_rock"]),
        ("mapped rock", f[f.rock_share >= 0.5]),
    ] + [(str(y), g) for y, g in f.groupby("year")]:
        for col in [
            "hold",
            "parallel_change_m",
            "specialist_change_m",
            "may_without_map",
            "may_model",
            "jun_carry",
            "jun_model",
            "jul_carry",
            "jul_model",
        ]:
            if col == "hold" or d[col].notna().all():
                rows.append(dict(group=group, method=col, **compare(d, col)))
        for name in ["may", "jun", "jul"]:
            rows.append(
                dict(
                    group=group,
                    method=name + "_watch",
                    **measure(d.cgwb_change_m, d[name + "_model"], d[name + "_alert"]),
                )
            )
    table = pd.DataFrame(rows)
    print(table[table.group == "all"].round(3).to_string(index=False), flush=True)
    save(table, folder / "scores.csv")
    return f


def run(folder):
    folder.mkdir(exist_ok=True, parents=True)
    check_identity()
    with threadpool_limits(limits=1):
        fixed_results(folder)
        x = history(observations("ap"))
        for completion in ("shallow", "deep"):
            backtest(x, 3, [2024, 2025], completion, folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/local"
    )
    run(parser.parse_args().out)
