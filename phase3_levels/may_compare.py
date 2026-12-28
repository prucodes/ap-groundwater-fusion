"""Compare prior-only and reconstructed variants. No automatic candidate selection."""

from pathlib import Path
import argparse
import json
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits
from evaluate_may import scores, summary, KEY, export
from may_horizon import HERE, STORE
from may_analogues import issued
from audit_local import paired


def previous(path):
    frame = pd.read_csv(path)
    f = frame[frame.date.str.endswith("-05")].copy()
    if (f.lastTrainingTarget > f.date).any() or f.lastTrainingTarget.isna().any():
        raise ValueError("Training cutoff required")
    if not ((pd.PeriodIndex(f.date, freq="M") + 3).astype(str) == f.target_date).all():
        raise ValueError("Expected three months")
    ids = json.loads(
        (HERE.parent / "app/data/mandal_groundwater_records_v2.json").read_bytes()
    )["records"]
    m = pd.DataFrame(
        [
            (i, s[0])
            for i, r in enumerate(ids)
            if len(s := r["identity"]["joinedSourceSeriesIds"]) == 1
        ],
        columns=["boundary", "mkey"],
    )
    f = f.merge(m[~m.mkey.duplicated(False)], on="mkey", validate="m:1")
    f["parallel_change_m"] = f.candidate - f.cur
    f["actual_check"] = f.target - f.cur
    f["t"] = pd.PeriodIndex(f.date, freq="M").asi8
    export(
        f[
            KEY
            + [
                "lastTrainingTarget",
                "parallel_change_m",
                "actual_check",
                "aquifer_type",
            ]
        ],
        STORE / "previous_ap.csv",
    )


def run(folder):
    variants = issued()
    # Commit to all 670 places before intersecting the sample.
    for name, a in variants.items():
        export(a, folder / f"prior-{name}-issued.csv")
    x = pd.read_csv(folder / "matched-308.csv")
    g = pd.read_csv(folder / "ap-state.csv").dropna(subset=["actual"])
    p = pd.read_csv(STORE / "previous_ap.csv")
    g = g.merge(p, on=KEY, validate="1:1")
    if not np.allclose(g.actual, g.actual_check, atol=1e-6):
        raise ValueError("State observations changed")
    export(g, folder / "ap-paired.csv")
    results = []
    errors = []
    scores(g, "paired AP", results, errors)
    for name, z in variants.items():
        prior = x[KEY + ["aquifer_type", "actual", "end_depth", "rock_share"]].merge(
            z, on=KEY, validate="1:1", how="left"
        )
        prior["hold"] = 0.0
        scores(prior, f"prior {name}", results, errors)
        export(prior, folder / f"prior-{name}.csv")
        x = x.merge(
            z[
                KEY + ["model", "risk", "top10", "stress_increment", "predicted_depth"]
            ].rename(columns={k: name + "_" + k for k in z if k not in KEY}),
            on=KEY,
            validate="1:1",
        )
        # A separate sensitivity, assuming the current monthly readings were available.
        x[name + "_adjusted"] = x.week + x[name + "_stress_increment"]
        for group, d in [
            ("all", x),
            ("original hard rock", x[x.aquifer_type == "hard_rock"]),
            ("mapped rock", x[x.rock_share >= 0.5]),
        ]:
            adj = d[name + "_adjusted"]
            results.append(
                summary(d, "hybrid", group, name, adj, adj.round(6) >= 2, adj)
            )
            errors.append(
                dict(
                    series="hybrid",
                    group=group,
                    **paired(d, "actual", name + "_adjusted", "week"),
                )
            )
    # Historical AP and CGWB levels forecast independently. Test agreement, never combine measured targets.
    a = g[KEY + ["model", "risk", "top10"]].rename(
        columns={"model": "ap_model", "risk": "ap_risk", "top10": "ap_top10"}
    )
    x = x.merge(a, on=KEY, validate="1:1", how="left")
    both = x[x.ap_model.notna()].copy()
    for group, d in [
        ("all", both),
        ("original hard rock", both[both.aquifer_type == "hard_rock"]),
        ("mapped rock", both[both.rock_share >= 0.5]),
    ]:
        for name, risk in [("AP", d.ap_risk), ("CGWB", d.risk)]:
            model = d.ap_model if name == "AP" else d.model
            results.append(
                summary(
                    d, "cross-network", group, name, model, model.round(6) >= 2, risk
                )
            )
        results.append(
            summary(d, "cross-network", group, "AP review", None, d.ap_top10, d.ap_risk)
        )
    export(pd.DataFrame(results), folder / "comparisons.csv")
    export(pd.DataFrame(errors), folder / "comparisons-paired.csv")
    export(x, folder / "all-methods.csv")
    export(
        x[x.major].sort_values("actual", ascending=False), folder / "case-review.csv"
    )
    print(
        pd.DataFrame(results)
        .query("group=='all'")[
            ["series", "arm", "n", "cases", "hits", "false", "mae", "within_issue_auc"]
        ]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE.parent / "data/raw/experiments/may-horizon"
    )
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if args.previous:
        previous(args.previous)
    with threadpool_limits(limits=1):
        run(args.out)
