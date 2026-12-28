"""Paired changes in absolute error, mandal-cluster uncertainty and measured well coverage."""

import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from local_inputs import HERE


def paired(x, y, new, ref):
    error = (x[new] - x[y]).abs()
    comparison = (x[ref] - x[y]).abs() if ref != "hold" else x[y].abs()
    delta = error - comparison
    by = delta.groupby(x.boundary).agg(["sum", "count"]).to_numpy()
    rng = np.random.default_rng(817)
    values = []
    for _ in range(40):
        sample = by[rng.integers(len(by), size=(100, len(by)))].sum(axis=1)
        values.extend(sample[:, 0] / sample[:, 1])
    return dict(
        rows=len(x),
        mandals=len(by),
        arm=new,
        reference=ref,
        mae=error.mean(),
        reference_mae=comparison.mean(),
        difference=delta.mean(),
        lower=np.quantile(values, 0.025),
        upper=np.quantile(values, 0.975),
    )


def run(folder):
    fixed = pd.read_csv(folder / "matched.csv")
    results = []
    for name, label, pairs in [
        (
            "matched",
            "cgwb_change_m",
            [
                ("may_model", "hold"),
                ("may_model", "parallel_change_m"),
                ("jul_model", "jul_carry"),
            ],
        ),
        ("ap-state", "actual", [("mapped", "control"), ("mapped", "hold")]),
        *[
            (kind + "-05", "observed", [("model", "without_map"), ("model", "hold")])
            for kind in ("shallow", "deep")
        ],
        *[(f"power-{lead}", "move", [("with_power", "control")]) for lead in (1, 3)],
    ]:
        f = pd.read_csv(folder / (name + ".csv")).dropna(subset=[label])
        subsets = {"all": f, "rock": f[f.rock_share >= 0.5]}
        if name == "matched":
            subsets["original hard rock"] = f[f.aquifer_type == "hard_rock"]
        for group, a in subsets.items():
            for arm, base in pairs:
                results.append(
                    dict(source=name, group=group, **paired(a, label, arm, base))
                )
    pd.DataFrame(results).to_csv(
        folder / "paired.csv", index=False, float_format="%.6f"
    )
    coverage = []
    for f in sorted(folder.glob("*-wells.csv")):
        all_sites = pd.read_csv(f)
        x = all_sites.dropna(subset=["observed_m"])
        if f.name.startswith("unknown"):
            x = x.merge(
                fixed[["boundary", "year"]], on=["boundary", "year"], validate="m:1"
            )
        y = x.observed_m
        hits = y.between(x.lower_m, x.upper_m)
        group = x.groupby(["boundary", "year"])
        extreme = group.actual.max().round(6) >= 2
        alert = (
            all_sites.groupby(["boundary", "year"]).risk.max().reindex(extreme.index)
            >= 0.35
        )
        multi = group.site.size() >= 2
        coverage.append(
            dict(
                source=f.stem,
                wells=len(x),
                coverage=hits.mean(),
                width=(x.upper_m - x.lower_m).mean(),
                groups=len(multi),
                multi=int(multi.sum()),
                well_span_median=(group.observed_m.max() - group.observed_m.min())[
                    multi
                ].median(),
                extreme=int(extreme.sum()),
                hits=int((alert & extreme).sum()),
                false=int((alert & ~extreme).sum()),
            )
        )
    pd.DataFrame(coverage).to_csv(
        folder / "coverage.csv", index=False, float_format="%.6f"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/local"
    )
    run(parser.parse_args().out)
