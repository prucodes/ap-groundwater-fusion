# Andhra Pradesh groundwater validation · 28 December 2026

**Keep the issued forecast and the parallel trial unchanged.** The most useful next experiment is to estimate change at CGWB wells from prior local CGWB seasons and the state forecast. Its average error improved on two retrospective August rounds. It missed every large decline at the 2 m threshold. Treat it as a research result only.

The production version remains `phase0-forecast-3m-1.1.0`. The weekly monitor confirmed 651 frozen pairs for February 2027 under `change-by-depth-1`. Their November origin is the latest monthly state observation. The published comparator was issued seven days earlier. Results are pending. See the [protocol](remote-validation-protocol.md) and [original evaluation and promotion rules](mandal-model-assessment-2026-12-28.md). There were no field visits or independent calibration measurements in this study.

## What predicts three-month change at CGWB wells?

Each case is one mandal in one round. Positive change is a deeper water table. Mean absolute error (MAE) is the average size of the miss in metres, regardless of direction. The target is the median change among returning CGWB sites. A mandal's median end depth is a separate outcome. Each column below compares the same cases.

| Method | 427 cases in 312 mandals | 60 cases with at least three locations |
|---|---:|---:|
| State parallel prediction applied directly | 1.970 | 1.398 |
| No change | 1.580 | 1.059 |
| State change multiplied by 0.440 | 1.560 | 1.038 |
| Earlier CGWB changes in the mandal, seasonal fallback | 1.502 | 1.048 |
| State forecast and earlier CGWB changes | **1.418** | **0.958** |
| Same method with test district excluded from fitting | 1.415 | 0.972 |
| CGWB station model requiring each starting observation | **1.324** | **0.875** |
| Same station model with district excluded from fitting | 1.336 | 0.870 |

**What the improvement means.** Without a new CGWB observation, the combined approach reduced change error by 28% versus applying the parallel prediction directly and by 10% versus no change. It uses the state origin depth, parallel change, difference from the state target month a year earlier and the median of at least two earlier local CGWB seasonal changes if available. Removing the local history raised error to 1.549 m. It improved over the history-only comparison in August 2022 (1.409 versus 1.449 m) and August 2023 (1.424 versus 1.538 m). On 360 cases with local history, error was 1.302 m. Direction accuracy for changes of at least 0.5 m fell from 68.8% for direct transfer to 64.5%. The 1.418 m result measures change on a different network. It cannot establish absolute depth accuracy at an arbitrary borewell.

**If the starting reading is available.** A separate small tree ensemble uses CGWB starting depth, coordinates, type, season and earlier same-well history. It achieved 71.7% direction accuracy on 304 clear movements, 253 of 427 within 1 m and 18 misses over 5 m. Error in median end depth was 1.356 m. Omitting the history features increased change error from 1.324 to 1.356 m. Across all 1,129 CGWB cases in 456 mandals over three later rounds, including November 2022 without matched state predictions, change error was 1.216 m against 1.475 m for no change. This broader set cannot be used to rank the state model. In earlier rolling tests the estimator beat no change in six of seven rounds. These earlier observations were subsequently used for training.

| Station-level check on later rounds | Station-windows | Station model MAE | No change MAE |
|---|---:|---:|---:|
| Dug wells | 1,224 | 0.870 | 1.202 |
| Bore wells | 699 | 2.556 | 2.609 |
| Tube wells | 21 | 2.125 | 2.324 |
| All well types at stations absent from fitting | 571 | 2.495 | 2.617 |

**Large falls remain unresolved.** Of 31 falls of 2 m or more in 427 cases, direct transfer found five with five false alarms. Scaling, combining older CGWB changes and using the station model each found zero at that threshold. A classifier prioritising the highest tenth each round found three of 31 with 41 false alarms. Sorting raw state changes found seven with 37 false alarms at that same 44-case budget. The classifier was trained on station events and its scores aggregated by median, so they have no calibrated probability interpretation at mandal level. No public warning is justified.

### Controls and limitations

- Only same-code, stable-location observations at depths strictly between 0 and 60 m enter the comparison. Co-located codes count once. State matches require one exact or alias-matched series per prototype boundary. The primary check excludes sites within 250 m of known AP historical or archived sensor coordinates. Across no buffer to 1 km, the sample changed from 444 to 363 and scaled error ranged from 1.527 to 1.619 m. Present coordinates cannot certify historical independence.
- The state-transfer fits used 304 August 2018 and 308 August 2019 cases available by the end of 2020. The station model used 7,547 station-windows from 816 stations through 2020. The main test starts in 2022. Earlier summaries exclude the current year and stop in 2020. Holding out districts excludes them from fitting each response function. Locally available historical observations remain valid inputs. These are observation-date hindcasts. Complete historical publication timestamps and the future returning-well roster were unavailable.
- The 427 comparisons share just **two monsoons**, with only 60 supported by three or more sites. Treating them as 427 independent weather events would overstate certainty. The station model and additional transfer checks followed inspection of the original test. Freeze specifications and require untouched rounds before decisions.
- The local [CGWB monitoring](https://cgwb.gov.in/en/ground-water-level-monitoring) series ends in August 2023. The [NWDP manual quarterly catalogue](https://nwdp.nwic.gov.in/en/dataset/gwl-manual-quarterly-central-ground-water-board-department) supplied no later usable AP observations in this review. A separate search of 2,458 later regional records yielded no points within the application boundaries. Coverage and retrieval gaps do not prove an absence of newer official measurements.

## Historical wells and irrigation

The [AP monthly archive](https://nwdp.nwic.gov.in/en/dataset/andhra-pradesh-gw-sf), [canals](https://nwdp.nwic.gov.in/en/dataset/canal) and [command areas](https://nwdp.nwic.gov.in/en/dataset/water-resource-project) remain useful map context. In the table, lower values mean smaller absolute depth errors in metres on the state network. Each test refits the same parallel model. No input was substituted for a measured outcome.

| Three-month state prediction | Original | Historical wells | Irrigation maps | Both |
|---|---:|---:|---:|---:|
| All 23,713 cases | 1.7066 | 1.7044 | 1.7080 | 1.7059 |
| 9,834 with earlier seasonal changes | 1.711 | 1.684 | 1.712 | 1.688 |
| 1,784 starting at least 20 m deep | 5.236 | 5.272 | 5.262 | 5.286 |
| Four held-out district groups | 2.117 | 2.103 | 2.117 | 2.111 |
| Separate CGWB change check, 427 cases | 1.970 | 1.980 | 1.979 | 1.975 |

- The main retrospective test uses monthly historical medians and interquartile ranges for depth and same-site three-month changes before June 2014. It requires at least three earlier years per feature and calendar month. Maps supply command area share and canal presence. There are 688 source series over 35 target months, January 2024 through November 2026. They do not equate to 688 distinct current mandal polygons. The original estimates were reproduced within 0.0000001 m in each fold.
- These editions became available later. For the always-available sensitivity, all 95% paired intervals with 3, 6 or 12 month blocks include zero. For wells the six-month interval spans −0.0096 to +0.0048 m. The point gain statewide is about 2 mm. No robust incremental benefit was established.
- A separate publication-month screen assumes immediate access at month end. The AP file first appeared in August 2026. It covered 280 test cases with **zero** eligible training support. Maps from November 2025 supported 3,251 later cases over July–November 2026. The map model scored 1.973 m against 2.036 m originally, 2.003 m using only the availability indicator, and 1.993 m for no change. Some apparent improvement comes from knowing when coverage began. Five months cannot establish a stable effect. Actual local import was in December 2026.
- Canal lines and project footprints include ongoing works. They say nothing definitive about water delivered to a farm. Prioritise dated outlet or field deliveries, command-to-mandal links and extraction records with a documented difference between missing and zero. Retest after an independent season.

## Daily sensor checks

The daily and weekly APWRIMS jobs run the same screen before aggregation. The 28 December snapshot collected at 09:00 IST contained 1,746 station records. Four were held out, two with conflicting station identity, one missing a depth and one at 179.636 m. Another 545 were older than 48 hours. The 1,197 active recorders covered 606 mandals. Of 102 marked for review, 95 had an annual change over 15 m and nine were flat across seven snapshots, including two in both groups. These are review requests. Individual sensor faults require independent evidence.

- Hold invalid metadata, conflicting name and coordinate keys, missing or nonfinite depths, readings outside the project's 0–120 m range and bad timestamps. This is a project screen, not a universal depth limit. Suppress invalid annual comparisons. Keep previously published data if coverage falls below 800 active or 800 paired stations, or time moves backwards. Prior snapshots retain their original values.
- Review zero readings, flat weeks, large annual changes, abrupt steps and returns within 25 cm of the pre-jump value. The jump test uses a 2 m minimum and, when available, eight robust standard deviations of recent differences. Stop at missing days. Keep review readings in active totals, label them on mandal cards and omit them from largest-fall rankings. Archive held evidence and daily flags separately. Each update replaces the same India date.
- Replay covered 69,848 stored station-days on 45 dates. There were 42 out-of-range values, 6,775 reviews and 364 abrupt changes. Of 363 jumps with next-day data, 26 returned within 25 cm. A return could reflect actual pumping. The old archive does not recover all missing timestamps or identity conflicts.
- In-memory offsets of ±3 m and ±5 m were detected in 103,024 of 108,802 (94.7%) and 96,194 of 99,212 (97.0%) eligible perturbations, respectively. All 44,291 simulated seven-day freezes triggered. The 3 m minimum caught 50.6% of 3 m offsets. Choosing 2 m after inspection added 125 review flags across 45 dates. Tests reuse snapshots and measure synthetic sensitivity only. Real precision and drift cannot be inferred.
- On 616 November comparisons, replacing manual monthly depths with the sensor-based estimate missed by 1.82 m with or without dropping flags, against 1.48 m carrying the prior hand reading forward. Keep measured monthly depths as the anchor.

## Next remote evidence and reproduction

Obtain dated CGWB station exports for later rounds with stable identifiers, depth datum, well type, dry and pumping flags and revision history. Use an agency crosswalk to identify duplicate networks. Request remote logger maintenance and calibration records and paired manual checks before declaring failures. See [USGS recording checks](https://pubs.usgs.gov/circ/circ1217/html/essential.html). Preserve non-reporting wells in coverage denominators. Freeze the next comparison before accessing outcomes and report event recall and false alarms separately from average error. Avoid promotion on mean error alone.

Use this release's data and the environment and upstream commands in the [original assessment](mandal-model-assessment-2026-12-28.md). Place the pinned NWDP monthly CSV in `data/raw/nwdp/monthly.csv`. Verify its digest against `phase3_levels/data/nwdp_sources.json`. Run the studies in order. Test records stay in the ignored experiment directory. Archived snapshots are already present.

```sh
python3 phase3_levels/remote_inputs.py
python3 phase3_levels/remote_cgwb.py
python3 phase3_levels/cgwb_local_study.py
python3 phase3_levels/validate_sensor_quality.py
python3 phase3_levels/validate_phase0.py
python3 -m pytest -q
```

Aggregate reports cover [state inputs](../../reports/remote_inputs.json), [CGWB comparison](../../reports/remote_cgwb.json), [conditional and transfer models](../../reports/cgwb_local_study.json) and [sensor replay](../../reports/sensor_quality_replay.json). The scripts write no production or shadow predictions.
