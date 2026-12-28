"""Produce a local verification list for large errors from first published forecasts."""
import json
from pathlib import Path

import pandas as pd

import build_forecast_ledger as ledger
from mandal_trial import WORK
from series_quality import screened


def review():
    records = json.loads(Path(ledger.RECORDS).read_bytes())["records"]
    observed = ledger.observed_by_source(records)
    places = {r["identity"]["joinedSourceSeriesIds"][0]: r for r in records
              if len(r["identity"]["joinedSourceSeriesIds"]) == 1}
    pending = screened()
    weeks = ledger.frozen_weeks()
    expected = json.loads(Path(ledger.OUT).read_bytes())
    if [(w["issued"], digest) for w, digest in weeks] != [(w["issued"], w["sha256"]) for w in expected["weeks"]]:
        raise ValueError("Published archive mismatch")
    seen, rows = set(), []
    for week, _ in weeks:
        for mid, (origin, target, point, lo, hi) in week["forecasts"].items():
            sid = week["sourceIds"].get(mid)
            if target <= week["issued"][:7] or (sid, target) in seen or target not in observed.get(sid, {}):
                continue
            seen.add((sid, target))
            series = observed[sid]
            actual, start = series[target], series.get(origin)
            error = round(point - actual, 6)
            if abs(error) <= 5:
                continue
            rec = places[sid]
            place = rec["identity"]
            path = [series.get(ledger.month_add(origin, n)) for n in range(4)]
            steps = [abs(a - b) for a, b in zip(path, path[1:]) if a is not None and b is not None]
            rows.append(dict(district=place["districtName"], mandal=place["mandalName"], series=sid,
                             version=week["model"], issued=week["issued"], origin=origin, target=target,
                             origin_m=start, month_1_m=path[1], month_2_m=path[2], measured_m=actual,
                             forecast_m=point, error_m=error, absolute_error_m=abs(error),
                             no_change_error_m=abs(actual-start) if start is not None else None,
                             outside_band=not lo <= actual <= hi if lo is not None and hi is not None else None,
                             direction_reversed=(point-start)*(actual-start) < 0 if start is not None else None,
                             complete_path=None not in path, largest_observed_monthly_step_m=max(steps, default=None),
                             flagged_regime_start=rec["assessment"].get("seriesRegimeStart"),
                             latest_screened_month=pending.get(sid)))
    summary = expected["scored"] or {}
    if len(seen) != summary.get("forecasts", 0) or len(rows) != summary.get("overFiveMetres", 0):
        raise ValueError("Miss counts differ from ledger")
    return pd.DataFrame(rows).sort_values("absolute_error_m", ascending=False) if rows else pd.DataFrame()


if __name__ == "__main__":
    misses = review()
    WORK.mkdir(parents=True, exist_ok=True)
    misses.to_csv(WORK / "review.csv", index=False, encoding="utf-8-sig", float_format="%.3f")
    print(len(misses), "large misses to review")
