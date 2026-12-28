"""Exploratory last-week features. Identify the inspected August sample and test other target months separately."""

from pathlib import Path
import argparse
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits
from local_forecast import (
    BKEY,
    DATA,
    HERE,
    fit_window,
    history,
    observations,
    period,
    window,
    summarize,
    truth,
    check_identity,
)
from evaluate_local import measure, save
from audit_local import paired


def predict(frame, lead, cutoff):
    sites = fit_window(frame, cutoff, recent=True)
    # Carry the last seven-day median if at least five days passed, else the monthly median.
    sites["week"] = sites.seen + sites.terminal.fillna(0)
    summary = summarize(sites).set_index(BKEY)
    g = sites.groupby(BKEY)
    summary["week"] = g.week.median()
    summary["week_sites"] = g.terminal.count()
    summary["target_month"] = str(pd.Period(ordinal=int(cutoff + lead), freq="M"))
    summary["year"] = (cutoff + lead) // 12 + 1970
    # No outcome information is used in the population or the forecasts above.
    z = summary.reset_index().merge(truth(sites), on=BKEY, validate="1:1")
    return z, sites


def stats(data, sample, lead):
    rows = []
    groups = {"all": data, "mapped rock": data[data.rock_share >= 0.5]}
    if "aquifer_type" in data:
        groups["original hard rock"] = data[data.aquifer_type == "hard_rock"]
    groups.update({str(k): v for k, v in data.groupby("year")})
    for name, subset in groups.items():
        d = subset[subset.observed.notna()]
        for rule in ["hold", "carry", "week", "model", "watch"]:
            pred = (
                d.model
                if rule == "watch"
                else 0.0 * d.model
                if rule == "hold"
                else d[rule]
            )
            rows.append(
                dict(
                    sample=sample,
                    lead=lead,
                    group=name,
                    method=rule,
                    eligible=len(subset),
                    unknown=int(subset.observed.isna().sum()),
                    **measure(d.observed, pred, d.alert if rule == "watch" else None),
                )
            )
    return rows


def run(folder):
    check_identity()
    folder.mkdir(exist_ok=True, parents=True)
    fixed = pd.read_csv(DATA / "fixed.csv")
    x = history(observations("cg"))
    results = []
    differences = []
    with threadpool_limits(limits=1):
        for lead in (3, 2, 1):
            f = window(x, lead)
            folds = [
                predict(f, lead, period(f"{year}-08") - lead)
                for year in [2024, 2025, 2026]
            ]
            z = pd.concat([p[0] for p in folds], ignore_index=True)
            save(z, folder / f"recent-eligible-{lead}.csv")
            rows = fixed.merge(z, on=["boundary", "year"], how="left", validate="1:1")
            if (
                not np.allclose(rows.observed, rows.cgwb_change_m, rtol=0, atol=1e-6)
                or not rows.n.eq(rows.sites).all()
            ):
                raise ValueError("CGWB benchmark changed")
            save(rows, folder / f"recent-fixed-{lead}.csv")
            results.extend(stats(rows, "August", lead))
            for grp, part in [
                ("all", rows),
                ("original hard rock", rows[rows.aquifer_type == "hard_rock"]),
            ]:
                for arm, base in [
                    ("week", "carry"),
                    ("model", "carry"),
                    ("model", "week"),
                ]:
                    differences.append(
                        dict(
                            lead=lead, group=grp, **paired(part, "observed", arm, base)
                        )
                    )
            wells = pd.concat([p[1] for p in folds], ignore_index=True)
            wells["year"] = wells.target // 12 + 1970
            wells = wells.merge(
                fixed[["boundary", "year"]], on=["boundary", "year"], validate="m:1"
            )
            save(
                wells[
                    [
                        "boundary",
                        "site",
                        "year",
                        "start",
                        "seen",
                        "week",
                        "risk",
                        "predicted_m",
                        "lower_m",
                        "upper_m",
                        "observed_m",
                        "actual",
                    ]
                ],
                folder / f"recent-sites-{lead}.csv",
            )
        save(pd.DataFrame(results), folder / "recent-scores.csv")
        save(pd.DataFrame(differences), folder / "recent-paired.csv")
        print("fixed comparison reproduced", flush=True)
        # Adjacent windows overlap. This is a sensitivity check, not an independent replication.
        windows = []
        for t in range(period("2024-01"), period("2026-11") + 1):
            if t % 12 != 7:
                z, _ = predict(f, 1, t - 1)
                windows.append(z)
        other = pd.concat(windows, ignore_index=True)
        save(other, folder / "recent-other.csv")
        results.extend(stats(other, "non-August", 1))
        save(pd.DataFrame(results), folder / "recent-scores.csv")
        print(
            pd.DataFrame(results)
            .query("group=='all' and lead==1")
            .round(3)
            .to_string(index=False)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/local"
    )
    run(parser.parse_args().out)
