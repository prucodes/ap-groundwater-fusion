# Can May identify August groundwater declines?

Study date 28 December 2026. The production forecast, existing trials and earlier monthly experiment stay separate. Positive change means deeper water. A major fall is a median site change of at least 2 m.

## Decision

Keep the existing forecast. Test the new candidates prospectively. There is insufficient evidence to promote either the level estimates or the alerts.

The benchmark contains 308 mandal-years across 157 mandals. The earlier parallel model missed all 33 falls (3 in 2024, 5 in 2025 and 25 in 2026). We had already examined these outcomes, so this is exploratory work. A site must pass all four monthly checks to contribute an outcome. Forecast inputs and review lists use only locations eligible at issuance. The fixed comparison is joined afterwards. This is a selected sample, often a single monitored site per mandal.

## What could be known in May?

**Dated inputs.** The [NOAA CPC NMME archive](https://ftp.cpc.ncep.noaa.gov/NMME/realtime_anom/ENSMEAN/) contains rainfall and temperature anomalies for the coming three months. The May issues have matching internal creation and HTTP last-modified dates no later than 7 May 2024, 15 May 2025 and 8 May 2026 in India. We use the three target months immediately following initialization. Bilinear sampling at the current prototype boundary centroids assigns climate information to places. The original grid is one degree and does not resolve wells.

A simple weather screen flags June–August rainfall at least 0.5 mm/day below normal with temperature at least 0.5 K above normal. On the 308 comparisons it flagged 19 of 33 declines with 56 false alerts. All 75 flags were in 2026. It caught nine of 13 original hard-rock cases with 46 false alerts. These are regional weather warnings. They cannot give a groundwater level. Its ranking barely distinguished nearby choices within a given year (within-year AUC 0.433).

We also tested two historical water-level models using a [2021 CGWB compilation](https://github.com/craigdsouza/cgwb/tree/caebf7e8dd2a099af52cd91a2828fd860914b2e3), historical rain and the dated May forecasts. Both models produced zero point detections at 2 m. Mean absolute errors for the predicted change were 2.202 m for bore/tube analogues and 1.747 m for dug analogues. For 2026 only, the [NWDP archive](https://nwdp.nwic.gov.in/dataset/ground-water-level-telemetry-daily-cgwb-as-assam) for 2021–25 was last modified on 24 January 2026. A model trained on those past changes with [aquifer polygons](https://nwdp.nwic.gov.in/dataset/aquifer-spread-area) dated November 2025 and weather produced 1.477 m error on 107 cases with zero point detections. Its highest-risk statewide decile included seven of 25 falls and nine false alerts in that sample.

**Observation-time reconstruction.** No immutable historical release timestamps were available for the current May measurements. Even the May 24 reconstruction cannot guarantee historical delivery. Today's corrected archive is used for this sensitivity only. CHIRPS revisions, current electricity estimates, observed monsoon weather and June–August measurements are excluded as predictors. All forecast inputs precede June in the issue year. Model fitting ends by the origin month, or the prior month if predicting before month-end. Later months are used for scoring.

| May CGWB method | Change MAE | Caught / 33 | False alerts | Caught / 13 original rock | Rock false alerts |
|---|---:|---:|---:|---:|---:|
| Hold May median | 1.533 m | 0 | 0 | 0 | 0 |
| Carry last seven days | 1.408 m | 1 | 0 | 1 | 0 |
| Weather and well point model | 1.492 m | 2 | 4 | 2 | 2 |
| Broader watch | — | 6 | 11 | 5 | 4 |
| Highest-risk decile | — | 12 | 17 | 5 | 6 |
| Dry-weather scenario | 1.332 m | 9 | 9 | 4 | 7 |
| Dry-weather scenario through May 24 | 1.408 m | 7 | 8 | 4 | 7 |

The full-month model uses monthly and final-week movements, same-region medians, prior seasonal changes, local aquifer fractions and dated weather. A separate classifier estimates relative risk. The watch combines a score of at least 0.35 or a point forecast of at least 2 m. For the decile we rank the entire eligible population at each cutoff before attaching outcomes. Counts above are restricted to the benchmark. There were 418 full-May eligible cases, 314 with at least one scorable site. The remaining six scorable cases were outside the original 308.

The dry-weather scenario was developed after the first results. It carries the final qualifying week and extends the positive March–May monthly trend with weights 1, 0.5 and 0.25. The multiplier is the negative forecast rainfall anomaly in mm/day plus half the forecast temperature anomaly in K, clipped to 0–1. This is an empirical stress test, with no claim of a physical water balance. It improved MAE over carrying the final week by 0.076 m (95% paired interval 0.009–0.142 m). The original hard-rock improvement of 0.040 m was uncertain (−0.077 to +0.158). Eight of its nine hits were in 2026. Across 2,772 other three-month comparisons it caught just 54 of 457 major falls. The general point model caught 133 with 95 false alerts on those windows. Windows overlap and reuse wells.

## AP state network and absolute levels

On 1,965 matched APWRIMS cases the earlier parallel candidate scored 1.767 m. The weather model scored 1.780 m. An exploratory equal average scored 1.715 m. Across 1,204 cases with at least half the mapped area in the rock group, the average reduced MAE from 1.734 to 1.648 m (0.086 m improvement, paired interval 0.054–0.118 m). It caught only one of 120 major declines in that subset. The state and CGWB series are different targets.

For the model closest to a calendar-time issue we use the previous completed AP month and predict August depth and May–August change separately. On mapped rock, absolute level error was 1.707 m versus 2.246 m carrying April (1,211 cases). The nominal 80% interval covered 83.2%. On CGWB with readings through day 24, the absolute level error across 313 scorable groups was 1.935 m versus 1.936 m carrying the partial level. The median-site interval covered only 63.9%. Predicting a change and predicting an absolute level are distinct when the reference month is incomplete or the monitored sites change.

## Forward test and stopping rule

A separate research ledger in `phase3_levels/data/may_horizon/forward` freezes calls once in the origin month. The initial 28 December issue targets March 2027. It covers 655 state mandals and 148 CGWB mandals, with overlap. Starting on day 25, a full weekly run can register one new issue while the month is open. It uses the latest complete prior state month, telemetry through day 24, and CPC forecasts available by day 24. It skips stale state inputs, refuses expired issues and verifies the previous hashes. A missed month stays missing. Rebuilds never download or issue. Only score a group after the target closes and all issued sites pass all months. Preserve raw input hashes, source receipts and issued forecasts. Keep this separate from the public product. More timely measurements and a true contemporaneous ledger matter more than more fitting on the same events.

First operational review after March closes and the observations arrive. First new monsoon review after August 2027. Proposed promotion gates are at least 10% lower MAE against the strongest same-target baseline and incumbent overall and on mapped rock, a paired interval favoring improvement, and an 80% range with 75–85% coverage. Evaluate event detection separately with at least 60% recall and precision. Require two unseen monsoons, at least 30 major falls overall and 10 on rock. The earliest full decision is after August 2028, subject to data sufficiency. If a candidate still misses these targets, close it without promotion. Resampling uses 4,000 paired draws clustered by mandal. Three historical monsoons cannot establish year-to-year reliability. These are proposed management thresholds, not published standards.

## Reproduction and sources

Run at the study commit with the project dependencies, scikit-learn 1.6.1, pandas 2.2.3 and Python 3.11. Archived numerical summaries use the committed input vintage. Later data revisions may cause the fixed-label checks to stop.

```sh
python3 phase3_levels/evaluate_may.py
python3 phase3_levels/may_compare.py
python3 phase3_levels/may_response.py
python3 phase3_levels/three_month_monitor.py
python3 -m pytest -q
```

Tables are written to `data/raw/experiments/may-horizon`. `t` is the month ordinal since January 1970. The comparator extract is an aligned subset of the earlier rolling research experiment, subject to a training-cutoff check. The applied forward experiment excludes late May inputs. The design file records the initial comparison. The dry scenario, paired state average, earlier water archives and robust regressions are additional exploratory tests.

[Schneider, Hänsel, Finger, Rustemeier and Ziese (2022), GPCC Full Data Monthly Product Version 2022 at 1.0°](https://doi.org/10.5676/DWD_GPCC/FD_M_V2022_100) provides historical June–August precipitation. The decadal files were retrieved from a [mirror](https://zenodo.org/records/24692185), checked against [DWD’s published file checksums](https://opendata.dwd.de/climate_environment/GPCC/full_data_monthly_v2022/10/readme_md5_10.txt) and internal 2022 histories. Hosting timestamps for the mirror are later. Only the vintage climate product and 1996–2016 historical outcomes enter the analogue exercise. Current-year forecast anomalies are matched to historical anomalies relative to 1991–2020. Gaussian weights span 45 km and 125 mm. The historical source has 19 usable years across 579 mapped mandals. Neither the historical nor modern monitoring network is a census of wells.

The [CPC archive](https://ftp.cpc.ncep.noaa.gov/NMME/realtime_anom/ENSMEAN/) is reduced to three-month anomalies at 670 query points. Creation dates, file modification dates and digests are in `cpc_vintages.csv`. `historical_sources.json` records the earlier source files. No live model consumes the new research outputs.
