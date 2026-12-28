"""Exploratory two-month release-lag sensitivity. No historical availability is assumed for live use."""

from pathlib import Path
import argparse
import pandas as pd
from threadpoolctl import threadpool_limits
from local_forecast import BASE, DATA, HERE, history, period, window
from local_transfer import state, regress


def inputs(x, power, lag=2):
    if lag < 1:
        raise ValueError("Lag required")
    p = power.sort_values(["boundary", "month"]).copy()
    p["origin"] = pd.PeriodIndex(p.month, freq="M").asi8 + lag
    p["max_to_date"] = p.groupby("boundary").feeders.cummax()
    p = p[p.feeders >= 0.7 * p.max_to_date]
    p = p.rename(columns={"month": "power_month"})
    return x.merge(p, on=["boundary", "origin"], validate="1:1")


def run(folder):
    gov = history(state())
    power = pd.read_csv(DATA / "power.csv")
    folder.mkdir(exist_ok=True, parents=True)
    with threadpool_limits(limits=1):
        for lead in [1, 3]:
            g = window(gov, 3)
            if lead == 1:
                g["target"] = g.origin + 1
                g["move"] = g.ahead1 - g.depth
            x = inputs(g, power)
            cols = BASE + ["rock_share"] + [c for c in x if c.startswith("frac_")]
            predictions = []
            for t in sorted(x.origin.unique()):
                if t < period("2025-07"):
                    continue
                train = x[(x.target <= t) & x.move.notna()]
                test = x[x.origin == t].copy()
                if len(train) < 150 or test.empty:
                    continue
                for name, features in [
                    ("control", cols),
                    ("with_power", cols + ["free_share", "feeders"]),
                ]:
                    test[name] = regress(train, test, features)
                test["train_until"] = train.target.max()
                predictions.append(test)
            z = pd.concat(predictions, ignore_index=True).dropna(subset=["move"])
            z[
                [
                    "boundary",
                    "month",
                    "power_month",
                    "feeders",
                    "free_share",
                    "rock_share",
                    "control",
                    "with_power",
                    "move",
                    "train_until",
                ]
            ].to_csv(folder / f"power-{lead}.csv", index=False, float_format="%.6f")
            for label, part in [("all", z), ("rock", z[z.rock_share >= 0.5])]:
                print(
                    lead,
                    label,
                    len(part),
                    part.boundary.nunique(),
                    part.month.min(),
                    part.month.max(),
                    "hold, control, power",
                    part.move.abs().mean(),
                    (part.move - part.control).abs().mean(),
                    (part.move - part.with_power).abs().mean(),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/local"
    )
    run(parser.parse_args().out)
