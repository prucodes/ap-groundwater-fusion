# Mandal groundwater study · 28 December 2026

The published forecast and the two existing trial archives are unchanged. These experiments run independently under `phase3_levels/data/local_study`. Positive change means water moved deeper. An event is a fall of at least 2 m between May and August.

## Final-week experiment

The monthly results below are preserved as a control. After examining their misses we added a separate `cg_recent` arm. It uses within-month movements, daily variability and the final seven calendar days. A usable day requires three good observations. At least five such days are required for the final-week median, otherwise the simple weekly baseline falls back to the monthly median. The trained model receives missing predictors. The two July 2025 weekly medians available among 84 eligible sites are a reason for caution.

| Information through July | August MAE (m) | Caught / 33 | False alerts | Caught / 13 on original hard rock | False alerts there |
|---|---:|---:|---:|---:|---:|
| Carry July median | 0.771 | 16 | 4 | 7 | 0 |
| Carry final week | 0.579 | 26 | 4 | 11 | 0 |
| Recent point forecast | 0.589 | 29 | 4 | 12 | 1 |
| Recent watch | 0.589 | 32 | 19 | 13 | 7 |

The recent forecast missed Mummidivaram, Kaikalur, Gudivada and Balayapalle. The broader watch still missed Mummidivaram (1.948 m, classifier score 0.343). Retaining extra floating-point precision in preliminary daily summaries moved this borderline case. The saved nine-decimal inputs govern the comparison. Reported watch hits by year were 3/3, 5/5 and 24/25, with 4, 13 and 2 false alerts. Among 383 July-eligible groups, 69 lacked qualifying outcomes, including eight recent watches. Only the 308 fixed comparisons count in the table. July site intervals covered 82.9% of 346 monitored site-years with a mean width of 2.40 m.

The last week of May reduced error to 1.408 m, including 1.612 m in the original rock subset, but detected only one decline. The May recent model detected two at 1.577 m error. Through June its watch caught 11 with five false alerts. None of the July gains can be credited to a May forecast.

For a further check, rolling fits for 32 other target months from January 2024 through November 2026 produced 3,360 observed comparisons after excluding 254 without outcomes. With the preceding month known, the recent point forecast caught 534 of 638 major declines with 80 false alerts (0.525 m). Carrying the final week caught 455 with 44 false alerts (0.568 m). The broader watch caught 573 with 143 false alerts. On mapped rock the recent point forecast caught 395/478 with 59 false alerts. These windows overlap and use the same networks. The watch is exploratory. Use the frozen forward calls for the next decision.

## Monthly models

| May to August comparison | Mandal-years | Hold May (m) | Model without polygons (m) | Model with polygons (m) |
|---|---:|---:|---:|---:|
| APWRIMS statewide | 1,978 | 2.087 | 1.997 | 1.976 |
| APWRIMS mapped rock | 1,211 | 2.058 | 1.927 | 1.902 |
| AP manual shallow, mapped rock | 236 | 1.897 | 1.290 | 1.300 |
| AP manual deep, mapped rock | 482 | 2.216 | 1.810 | 1.773 |
| CGWB, fixed sample | 308 | 1.533 | 1.799 | 1.799 |

Values are mean absolute errors of the median change among matched locations. State and CGWB comparisons cover 2024–26. The construction-specific AP series ends in May 2026, so those tests cover 2024–25. With 4,000 paired resamples by mandal, the mapped APWRIMS improvement over holding May on rock was 0.156 m (95% interval 0.098–0.212). Adding the geology alone saved 0.024 m (0.014–0.035). Shallow wells did slightly worse with the map. The resampling keeps years together within each mandal. It cannot account for statewide weather shocks or establish future performance.

## Independent decline check

The fixed sample contains 308 mandal-years across 157 mandals and 346 site-years. The earlier change-by-depth trial missed all 33 declines. The historical hard-rock subset is preserved even when the new geology changes the class. This is a retrospective test on a previously inspected cohort, with 3 events in 2024, 5 in 2025 and 25 in 2026. The public forecast was not scored here.

| Information through | Method | Error (m) | Caught / 33 | False alerts | Caught on original hard rock / 13 | False alerts on original hard rock |
|---|---|---:|---:|---:|---:|---:|
| May | Existing parallel trial | 2.191 | 0 | 3 | 0 | 1 |
| May | Local point forecast | 1.799 | 0 | 12 | 0 | 6 |
| May | Local watch | 1.799 | 2 | 18 | 2 | 10 |
| June | Local watch | 1.214 | 10 | 5 | 5 | 2 |
| July | Carry July level | 0.771 | 16 | 4 | 7 | 0 |
| July | Local point forecast | 0.770 | 22 | 8 | 10 | 3 |
| July | Local watch | 0.770 | 25 | 14 | 11 | 4 |

The watch flags a median anticipated or already observed fall of 2 m, or a median site classifier score of at least 0.35. A watch changes only the alert decision. The July watch issued 39 alerts on the benchmark and missed eight declines. Balayapalle and Vontimitta were the remaining original hard-rock misses. On the new mapped-rock definition it caught 19 of 23 with ten false alerts. The July error advantage over carrying July was indistinguishable from zero (paired difference −0.001 m, interval −0.034 to +0.033). Among all 383 July-eligible groups, 69 had no complete qualifying site, including eight alerts. Six additional groups with observations fell outside the frozen comparison.

The July watch caught 3/3, 4/5 and 18/25 across the three years, with 3, 9 and 2 false alerts respectively. Most additional detections came from one season. May models transferred from AP shallow, deep and state data scored 1.644, 1.626 and 1.764 m. None beat persistence. Compare new forecasts with both May baselines before using the watch for decisions.

## Measurement and modelling

- [CGWB telemetry](https://nwdp.nwic.gov.in/dataset/ground-water-level-telemetry-daily-cgwb-as-assam) uses the AP resources identified by URL and agency inside the catalogue. Six-hourly signed readings are negated, restricted to depths strictly between 0 and 60 m, reduced to daily medians, then monthly medians. Conflicting timestamps are dropped. A month needs 20 days, at least three valid samples per calendar day on average, 95% plausible readings, five distinct valid values, no gap over seven days, and no intraday range or successive-day jump over 5 m. Gaps count against the resumption month. The December snapshot accepted 7,572 of 10,662 months including partial December. Only completed calendar months can be used.
- Map locations inside exactly one prototype polygon. Exclude ambiguous labels at identical coordinates and CGWB locations within 250 m of the frozen AP reference coordinates. These screens reduce duplication and can also reject genuine extremes. They cannot establish full hydrological independence. Update the exclusion coordinates when the state inventory changes.
- [Principal aquifers](https://nwdp.nwic.gov.in/dataset/aquifer-spread-area) are clipped in a local equal-area projection and dissolved within each formation class. Predictors use fractions across all 670 mandals. Mapped rock means at least half the area in BG, GR, BS, CK, GN, IN, KH, QZ or SC. This proxy does not measure fracture density or prove the screened aquifer at a well.
- [AP manual wells](https://nwdp.nwic.gov.in/en/dataset/andhra-pradesh-gw-sf) use the existing coordinate, block, depth and copied-month checks. The 30 m construction split is an exploratory convention. Unknown, inconsistent and implausible construction depths are excluded. Separate models fit completions at most 30 m and over 30 m. CGWB telemetry lacks defensible construction IDs and stays unclassified.
- Train gradient-boosted trees on all prior eligible monthly windows ending by the observation cutoff. Use depth, exact calendar lags, seasonal movement, same-class local spread, [CHIRPS](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global) through the preceding month and map shares. The short model fits remaining movement and a separate classifier for total three-month decline. First determine membership using only observations through the cutoff, then score the median of individual changes with all months observed. Historical revisions and publication lag are unknown. These are observation-time experiments.
- The nominal 10th–90th percentile well ranges covered 83.1% of shallow and 80.6% of deep AP observations. Coverage on CGWB was only 64.5% in May and 73.4% in July. The reported mandal envelope runs from the lowest lower bound to the highest upper bound across monitored sites. It has no guaranteed area-wide coverage. Only 34/308 comparisons had more than one CGWB site. The median within-group August span there was 4.86 m. Five additional groups had a severe local fall hidden by the median. The July maximum-site score flagged 27 of 38 groups with any severe fall and 14 false alerts. This score is a ranking, not a calibrated probability.
- [APCPDCL](https://www.apcpdcl.in/agl-sales-report-FY-26.php) supplied usable text for 27 months through July 2026. Three reports need review, including the August and September scans. The parser keeps unique section names, at least three identifiable feeders and plausible agriculture shares. It uses the ratio of assessed agricultural sales to total feeder energy and feeder counts. A section is only a geographic proxy. The ratio cannot establish pumped water volume. The experiment requires at least 70% of the largest feeder count seen to date and assumes a two-month reporting lag. Actual first retrieval dates are logged separately. A one-month APWRIMS test improved from 1.231 to 1.217 m across 750 cases. For three-month rock forecasts, 347 cases worsened from 1.974 to 1.977 m. Power remains excluded from issued predictions.

## Operation and reproduction

The optional weekly steps refresh CGWB and power, then issue and score a separate ledger. Rebuilds skip downloads. Dates are UTC and a forecast uses the preceding completed month. A lead of one is labelled in-month because the target month has begun by issuance. New calls are written once, checksummed and scored only after the target closes. Missing sites stay incomplete. The AP construction archive requires a reviewed new release. Do not fill late observations with a retrospectively issued forecast.

Run from this commit with Python 3.11, pandas 2.2.3, scikit-learn 1.6.1 and the project requirements. The scripts write evaluation files under the ignored `data/raw/experiments/local` folder. Check out this data vintage to reproduce the exact comparison. Later telemetry revisions trigger a benchmark mismatch if labels or site counts change.

```sh
python3 phase3_levels/evaluate_local.py
python3 phase3_levels/local_transfer.py
python3 phase3_levels/evaluate_local_power.py
python3 phase3_levels/audit_local.py
python3 phase3_levels/evaluate_local_recent.py
python3 -m pytest -q
```

For an offline input rebuild, place the pinned AP monthly CSV and principal aquifer ZIP under `data/raw/nwdp` as `monthly.csv` and `principal.zip`. Run `local_inputs.py`. The two CGWB URLs in `local_telemetry.py` map to `cg21.csv` and `cg26.csv`. Pass `--online` for a network refresh. The power collector requires Poppler. Report URLs, SHA-256 digests and first-seen dates are in `power_sources.csv`. Review held reports and unverified section boundaries before expanding coverage.
