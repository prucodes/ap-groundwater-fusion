# Mandal groundwater accuracy · 27 December 2026

> Historical snapshot. The [28 December assessment](mandal-model-assessment-2026-12-28.md) updates the forecast cutoffs, error estimates, display rules and GRACE-DA date.

**Use the maps to prioritise field checks. Keep the outlook experimental.** The released model (v1.1.0) has no scored outcomes yet. A mandal estimate represents an aggregate depth below ground. Individual wells in the same mandal can behave differently.

## Three different questions

| What was checked | Cases | Mean absolute error | Repeating the last measured depth |
| --- | ---: | ---: | ---: |
| Same-month estimate, rolling historical tests | 16,294 | 0.90 m | 1.03 m |
| Three months from the observation, rolling historical tests | 22,280 | 1.80 m | 2.22 m |
| Published forecasts matched to later measurements, v1.0.0 | 636 | 2.20 m | 2.56 m |

The [model card](../../app/data/model_card.json) includes 12 historical retraining dates for the three-month test. A separate same-month holdout found average errors of 0.59 m at 0–5 m and 3.77 m at 30 m or deeper. Neither historical test establishes the accuracy of the current release.

The 636 published predictions all carry an issue date of 28 September 2026. One targets October and **635 target November**. The three months run from the original monthly observation. The lead from publication was shorter in every case. Nearby mandals share seasonal conditions, so this is largely one weather event.

## Where the earlier version struggled

| Depth at the start | Mandals | Average absolute error | No change | Within 1 m | Within 2 m | Missed by over 5 m |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Under 5 m | 183 | 0.75 m | 1.20 m | 132 | 169 | 1 |
| 5 to under 10 m | 222 | 1.56 m | 2.29 m | 98 | 161 | 8 |
| 10 to under 20 m | 155 | 2.91 m | 3.25 m | 47 | 75 | 21 |
| 20 m and deeper | 76 | 6.12 m | 5.24 m | 16 | 26 | 36 |
| All | 636 | 2.20 m | 2.56 m | 293 | 431 | 66 |

The earlier model reduced average absolute error by 14.2% overall. It placed water 0.63 m too close to the surface on average. Its 80% range contained 75.6% of outcomes overall and 57.9% for depths of at least 20 m. The [independent network check](../../app/data/cross_network_check.json) also shows a drop in getting the direction right on clear moves, from about 89% in typical seasons to 38% when the usual pattern broke. Direction alone cannot establish accuracy in metres.

As a sensitivity check, blending each old forecast with its starting level using the [65/35 seasonal rule](../../phase3_levels/outputs/forecast_shrink.json) would move overall error from 2.200 to 2.192 m. At 20 m and deeper it falls from 6.123 to 5.422 m, still worse than 5.242 m for no change. Under 5 m it rises from 0.754 to 0.833 m. This retrospective exercise isolates one adjustment. It cannot validate v1.1.0 or justify a new statewide weight.

## How the scores were corrected

The [ledger](../../app/data/forecast_ledger.json) previously joined on temporary page identifiers. Those can move or be reassigned. The [identity index](../../phase3_levels/data/forecast_ledger_identity.json) matches each archived prediction to the unique groundwater series in its original publication using source membership, the model version, months, prediction and both interval bounds. It uses no later measurement values. All 20 archived files remain unchanged.

We count the first issue before each target month for each original series. Fourteen late-only pairs and nine unmatched pairs were excluded, leaving 2,593 tracked and 636 measured. Separately, each model version has its own first-issue score. The two versions overlap on 652 January 2027 targets, so their totals must never be added. The first v1.1.0 tests are for January and February 2027, with 652 series in each month. December outcomes alone cannot validate v1.1.0.

The current edition has 655 forward outlooks across 670 records. Eleven expired forecasts are omitted from current views and field exports. Retain all historical records for the audit.

## What would improve confidence

1. Score each version after observations arrive. Show error, bias, large misses and range coverage by actual publication lead, depth, district and season. Compare the same mandals and target months. Require evidence across wet and dry conditions before making broad claims.
2. Investigate the 66 large misses first, especially the 36 deep ones. Check changing well membership, measurement units, depth reference and abrupt breaks. Verify whether local pumping or canal delivery helps explain the remaining errors.
3. Run competing forecasts without changing the public values. Compare no change, seasonal history and depth-specific models on later months and held-out places. Calibrate ranges on earlier validation data and check them on untouched months. Fall back to a simpler estimate or withhold a number where the model repeatedly loses.
4. Carry out the [proposed field check](../../app/data/field_check.json) with a field partner. It covers 100 wells in ten mandals across two districts, every two weeks for 13 rounds. Keep independent checks separate from training. Validate [sensor aggregation](../../app/data/sensor_wells_check.json) before substituting daily data for a missing monthly measurement.
5. Resolve retained inputs, geographic gaps and permissions in the [application review](application-review-2026-12-27.md). Agree on tolerable errors for each intended decision with the field team.

## Reproduce the check

From a checkout with full history, rebuild the index with `python3 scripts/reconcile_forecast_identities.py`. The weekly run uses the checked-in index. Run `python3 phase3_levels/build_forecast_ledger.py` to generate the summary and `python3 -m pytest tests/test_forecast_ledger.py -q` to verify it. The model and published prediction values were unchanged in this review.
