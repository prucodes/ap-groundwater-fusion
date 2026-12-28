# Can Andhra Pradesh rely on a three-month mandal groundwater forecast?

**Scientific and operational assessment · 28 December 2026 · Research release only**

**Recommendation.** Keep the published method under observation. Run the new model alongside it. Use both to help decide where to verify conditions. Require a recent local measurement for a well, pumping, supply or crop decision. The available evidence cannot certify absolute mandal depth across seasons or establish safety at an individual well.

The best experimental point forecast lowered average absolute error by **7.3% against the direct estimator** and **5.7% against a retrospective reconstruction of the published adjustment**. The later model has no measured prospective outcomes. Large falls are easy to miss. The candidate's uncertainty ranges scored worse and its estimates of change lost to a zero-change reference on another network. These results rule out automatic promotion.

## 1. The evidence is answering four different questions

| Question | Evidence | Finding |
| --- | --- | --- |
| Did issued forecasts work? | [20 archived weeks](../../app/data/forecast_ledger.json), earliest valid issue per source and target | 636 scores for v1.0.0, average absolute error 2.20 m versus 2.56 m for repeating the reading. No v1.1.0 scores. |
| Does the existing direct estimator pass the project's historical release test? | [Corrected evaluation](../../phase3_levels/outputs/phase0_evaluations.json), 22,280 three-month pairs | Yes at three months. Six months fails against last year's depth. |
| Is there a better estimator on matched historical observations? | [Paired trial](../../reports/mandal_trial.json), 23,713 three-month pairs | The new model improves average point accuracy. The size and consistency of the improvement depend on place and depth. |
| Does it transfer to other wells? | [CGWB network test](../../reports/mandal_network_trial.json), 1,729 historical changes | Direction agreed for 73.9% of clear moves. Average change error was 2.10 m against 1.86 m for no change. Independent pilot still pending. |

Depth is in metres below ground. A larger value means a lower water table. Bias is forecast minus measured depth. Positive bias means the model expected deeper water. A mandal source series can aggregate several wells. Stable source identifiers, temporary map areas, monitoring stations and independent samples have different counts. The 688 historical series must not be reported as 688 independently validated geographic mandals. The latest application has 670 prototype areas, including 666 with model output.

## 2. First audit the clocks

The previous quarterly backtest admitted outcomes between the first origin and the start of the target quarter. A January prediction based on October cannot train on November or December readings. The corrected [cutoff](../../phase3_levels/train_multihorizon.py) restricts every fit to labels available by the earliest origin, recomputes local means within training data and records the two dates. This follows [rolling forecast origin evaluation](https://otexts.com/fpp3/tscv.html).

| Horizon | Cases | Direct model MAE | Repeat previous depth | Same month last year | Release test |
| --- | ---: | ---: | ---: | ---: | --- |
| 3 months | 22,280 | 1.8634 | 2.2205 | 2.4367 | Pass |
| 6 months | 22,238 | 2.5109 | 2.9902 | 2.4330 | Hold |

The three-month estimate supersedes 1.8012 m. The historical test requires a 5% improvement over each baseline overall and an improvement over persistence in each terrain group. Only three months is published. A same-month estimate has a different task and cannot establish future accuracy. No published forecast value or range was replaced by this experiment.

The actual issue date matters. Of the 636 scored first issues from 28 September, 635 targeted November and one targeted October. Those leads were 34 and 3 days to the start of the target month. Three months counts from the observation. The archive therefore says little about seasonal reliability. It excludes late forecasts and unresolved identities. The [version breakdown](../../app/data/forecast_ledger.json) scores each version's first issue independently. Counts can overlap.

- Overall, 293 were within 1 m, 431 within 2 m and 66 missed by more than 5 m. The 80% ranges covered 75.6%. Starting at 20 m or deeper, the 76 forecasts averaged **6.123 m** error versus **5.242 m** for no change.
- Among the 66 large errors, 46 predictions were too shallow, 41 got the direction wrong, 44 lost to no change and 59 fell outside their range. Of 65 complete monthly paths, 14 had a single step of at least 10 m. No recorded break flag explained the misses. Counts overlap. The [review export](../../phase3_levels/mandal_miss_review.py) preserves the intermediate depths and missing months.
- Check Dornala (31.95 m error), Ramasamudram (27.04 m) and Nallamada (25.34 m) first. Obtain the dated well roster, instrument and unit, measuring point, recent pumping and local supply records. Reconcile each well with the reported aggregate before deciding whether an abrupt movement was physical or a reporting change. The source history alone cannot distinguish these causes.

## 3. Paired historical experiment

We wrote an [internal protocol](mandal-validation-protocol.md) before fitting the point candidate. This is a retrospective analysis of data used in earlier project development. There was no external preregistration. Revisions, historical geography corrections, assumptions about when origin inputs were released and selective availability of outcomes can affect all scores.

The experiment uses 12 quarterly fits covering January 2024 through November 2026, 35 target months in 28 districts. It keeps a measured outcome even when that later month lacks a lag required to make its own forecast. This explains the larger sample than the release test. The two scores must be compared within their respective samples. All methods in the table use the same eligible source-months. Statewide copied months are excluded. The test uses the source's own earlier measurements, no future rain and no field-pilot labels.

| Three-month estimator | MAE m | RMSE m | Bias m | Within 1 m | Within 2 m | Over 5 m off |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Repeat origin | 2.244 | 3.801 | −0.153 | 40.2% | 64.8% | 9.8% |
| Same month last year | 2.473 | 4.612 | −0.342 | 45.8% | 66.3% | 12.5% |
| Direct tree estimator | 1.841 | 3.200 | +0.122 | 49.0% | 72.6% | 7.7% |
| Model the change, pooled | 1.753 | 3.251 | +0.034 | 52.8% | 75.4% | 7.1% |
| Add local features | 1.715 | 3.181 | −0.021 | 53.8% | 76.0% | 6.9% |
| Equal blend with depth specialists | **1.707** | **3.158** | −0.026 | **54.0%** | **76.0%** | **6.9%** |
| Reconstructed blend, fixed retrospective adjustment | 1.810 | 3.180 | +0.251 | 50.1% | 73.3% | 7.5% |

The [change model](../../phase3_levels/mandal_trial.py) learns a robust change with gradient boosted trees and adds it to the measured origin. It combines past levels and changes, coordinates, terrain, specific yield, prior rainfall and local departures, historical seasonal movements and deep soil moisture. The specialist gets half the weight only with at least 500 training cases in its starting depth group. Comparing the pooled model with the direct estimator changes the loss, hyperparameters and target together. Improvement cannot be attributed to just one change.

The [replay](../../reports/mandal_trial_replay.json) refits quantiles and blend weights using earlier observations. Its unadjusted MAE was 1.812 m. Applying the fixed July–November coefficient of 0.65 learned on 25 November 2026 to earlier periods gives 1.810 m. This is a secondary reconstruction with hindsight, distinct from actual issued predictions.

**How stable is the result?** We used 5,000 paired circular block resamples of whole target months, preserving cross-mandal dependence within months. Negative differences favor the candidate. With three-month blocks the MAE difference against the direct estimator was −0.134 m (95% percentile interval −0.185 to −0.087). Six- and twelve-month blocks retained the sign. The difference against the reconstructed fixed adjustment was −0.103 m (−0.158 to −0.035). Against the local model alone it was just −0.009 m (−0.017 to +0.001). **The additional benefit of specialising by depth remains uncertain.** Only 35 months were available. The intervals describe sampling sensitivity conditional on these fits and data. No multiple-comparison claims are made for subgroups.

- The candidate beat the direct estimator in 471 of 688 series, 26 of 28 districts, 11 of 12 quarters and all three target seasons. Markapuram, Polavaram and October–December 2025 were exceptions. It beat persistence in 633 series and the fixed replay in 493. Each series contributed 4–35 observations. Equal weight per series gave 1.733 m against 1.873 m direct. See [sensitivity results](../../reports/mandal_trial_stress.json).
- The near-zero overall bias hides **−0.44 m in January–May and +0.86 m in October–December**. Markapuram range coverage was only 66.3%. The four-fold district holdout, with a fixed October 2023 cutoff, favored the simpler local model at 1.957 m over 2.117 m for the specialist blend, 2.244 m for persistence and 3.313 m direct. Districts were withheld from fitting. Their own past measurements were still available. This [spatial blocking approach](https://uni-freiburg.de/enr-biometry/wp-content/uploads/sites/386/Roberts_et_al-2017-Ecography.pdf) tests transfer among measured places. It cannot establish skill in ungauged areas.

## 4. Where precision fails

| Starting depth | Cases | Repeat m | Direct m | Candidate m | Within 1 m | Miss over 5 m | 80% range coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Under 5 m | 9,506 | 1.27 | 0.90 | 0.79 | 74.7% | 0.8% | 86.3% |
| 5 to under 10 m | 7,741 | 2.00 | 1.58 | 1.46 | 49.9% | 3.0% | 82.3% |
| 10 to under 20 m | 4,682 | 3.16 | 2.82 | 2.63 | 32.7% | 14.4% | 79.5% |
| 20 m or deeper | 1,784 | 6.10 | 5.41 | 5.24 | 18.1% | 36.0% | 75.9% |

At 20 m and deeper, the change versus the direct estimator was −0.172 m, with a block interval from −0.360 to +0.066. Improvement in this group is unresolved. Hard-rock areas had 73.8% range coverage across depths.

**Ranges.** Calibration uses earlier out-of-time absolute errors by starting depth and target season. The 80% radius uses the finite-sample rank rounded up, falling back to the depth group if the season has fewer than 150 cases. Ranges are empirical. Serial dependence and changing conditions limit their interpretation. We used the [interval score of Gneiting and Raftery](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf), width plus ten times the distance outside the range. Lower is better.

| Method | Coverage | Mean width | Interval score |
| --- | ---: | ---: | ---: |
| Retrospective replay | 81.9% | 5.73 m | **8.997 m** |
| Symmetric candidate | 82.9% | 5.41 m | 9.236 m |
| [Exploratory asymmetric alternative](../../reports/mandal_interval_trial.json) | 82.6% | 5.38 m | 9.114 m |

**Censoring risk.** The current ingestion rule accepts depths above zero and below 60 m. After removing statewide copied months, 456 raw values reached or exceeded 60 m, three at least 200 m. In the test period there were 29 such readings across five series. For 11 with usable origins, treating those values as genuine raised candidate error from 1.707 to 1.715 m overall. On the 11 themselves the candidate averaged **19.93 m** versus 17.93 m for persistence and 24.15 m direct. See the [screen sensitivity](../../reports/mandal_depth_sensitivity.json). The remaining cases have no fair comparison. Verify source units, well identity and true deep conditions before changing the filter. Giddalur and Ramasamudram have current depth review flags.

**What the app withholds.** Eleven expired outlooks remain outside decision views. Five more are held where both the published deep group (at least 30 pairs) and comparable historical rainfall conditions lost to persistence. This leaves 650 visible estimates in this edition. This is a conservative display rule, independent of the experimental model. The original values remain in scoring. The rule uses pooled evidence and has no proven decision benefit yet. Track the withheld cases too.

## 5. External evidence and an additional field-use test

**CGWB.** The [network comparison](../../reports/mandal_network_trial.json) uses manual station readings through August 2023 from the repository's India Data Portal archive. We compared station changes in May–August and August–November, then took their median within each boundary. We excluded moving station coordinates, unresolved or shared boundaries, and windows with copied state months. We required one matched state source series and the same forecast cases. These are historical point predictions from the pre-2024 rolling runs. CGWB readings were excluded from model fitting. Physical overlap of wells remains unverified. This is separate from the 2024–26 test and cannot establish absolute depth at a different well.

- Across 868 stations and 403 mandals, there were 1,729 comparisons in 2018–20 and 2022–23. On the 1,214 with median movement at least 0.5 m, the candidate agreed in direction 73.9% of the time. The simpler local model achieved 75.1% and measured state changes agreed 76.9%. In 338 clear moves opposite to the prior-year reference, candidate agreement was just **20.1%**.
- Mean absolute difference in change was 2.102 m for the candidate, 2.080 m for the simpler model, 3.242 m for the historical blend, 2.766 m for measured state changes and 1.862 m for no change. Requiring at least three CGWB stations left 315 pairs and the candidate still lost to no change, 1.689 m versus 1.382 m. Different station types, screens, dates and local responses matter.
- The [app's historical blend comparison](../../app/data/cross_network_check.json) retains a broader sample, including outlines with multiple state series averaged together. On those 1,788 comparisons it scored 3.22 m against 1.83 m for no change. Use the matched sample above to compare methods.

**Severe falls.** A point estimate optimised for absolute error is a poor alarm. It predicted a fall of at least 5 m in only 52 of 1,126 observed cases. It caught 1,696 of 4,476 falls of at least 2 m. Thresholds here are illustrative. After seeing these results, we tested a [separate ranking model](../../reports/mandal_risk_trial.json) for each event using the same time cutoffs. The model orders field checks by estimated risk. The budget is rounded up each month across all eligible starts, including 74 whose outcomes are missing. Hits are assessed only where outcomes are observed.

| Fall | Monthly capacity | Events found | Share found | Confirmed among checked cases with outcomes |
| --- | ---: | ---: | ---: | ---: |
| At least 2 m | 10% | 1,271 of 4,476 | 28.4% | 53.2% |
| At least 2 m | 20% | 2,200 of 4,476 | 49.2% | 46.2% |
| At least 5 m | 10% | 605 of 1,126 | 53.7% | 25.3% |
| At least 5 m | 20% | 886 of 1,126 | 78.7% | 18.6% |

For 5 m falls, a deepest-first queue with the same 10% budget found 362. Limiting all rankings to the measured cases gave 604 hits from the classifier, 461 from the candidate point changes and 448 from replayed changes. The classifier's mean squared probability error was 0.0355 versus 0.0453 for the training event frequency. There were many false alarms. This is exploratory, uses the same historical outcomes that motivated the question and has no live alert role.

## 6. Data connections and the next decision

The source dates below are for the reviewed edition. A working connection does not guarantee current observations.

| Input | Verified state | Remaining constraint |
| --- | --- | --- |
| APWRIMS and CHIRPS | Groundwater and rainfall through November 2026, last fetched 21 December. Model build 21 December. | Portal use approval is pending. Daily sensor data cannot automatically replace monthly readings. |
| NASA / NDMC GRACE-DA | [Receipt](../../data/refresh_receipts/nasa_grace.json) ties three rasters to the [publisher's NetCDF file](https://nasagrace.unl.edu/globaldata/20261221/GRACEDADM_CLSM025_GL_7D.A20261221.020.nc4). Model time 22 December, fetched 28 December, 84 valid values at 28 district points. | Regional percentiles only. The date comes from the data coordinate. |
| CGWB IN-GRES | [Connection audit](ingres-connection.md) found a DNS failure. Retained 2025–26 assessment, 688 units and 664 boundary matches. | Retry the verified endpoint and validate both years. Keep the prior vintage visible until it passes. |
| Extraction and irrigation | [CGWB 2024 assessment](https://www.jalshakti-dowr.gov.in/static/uploads/2024/12/ef14a888b8fda9609ebb2d776720b52a.pdf) is used only from August 2026 after local availability. | There was no earlier labelled support to establish an incremental benefit. Annual draft cannot identify monthly pumping. |
| e-Panta and field-inlet delivery | [Private import and replay instructions](../agriculture_inputs/README.md) check mapping, control totals, release and import times. Retain missing values separately from metered zero. | No approved bookings, delivery export or command mapping was supplied. No public-model use. Reservoir releases do not measure field receipt. |

[Seasonal groundwater modelling research](https://hess.copernicus.org/articles/29/3405/2025/) motivates testing shared and local information. [India research on rainfall and abstraction](https://www.nature.com/articles/ngeo2869) motivates measuring both. These studies do not validate Andhra Pradesh mandal estimates. Test incremental skill on identical future cases once approved, dated extraction and delivery records exist.

1. **Prospective comparison.** The [28 December trial archive](../../phase3_levels/data/mandal_trials/2026-12-28.json) freezes 651 February 2027 pairs. Agali's candidate exceeded 60 m and was excluded. The published comparator was issued on 21 December. Treat the difference in timing as a limitation. Future same-day comparisons are scored separately by published version. January 2027 is the first large pending test of v1.1.0. Never pool the two versions' overlapping results.
2. **Field validation.** The [proposed pilot](../field_pilot/README.md) has 100 slots, ten mandals in two districts and 13 planned rounds. Zero readings have been supplied. Confirm consent, fixed well identities and source independence. Keep raw measurements private. Preserve dry outcomes and exclusions. Score completed months with at least three eligible wells per mandal. A panel median measures this sample. A two-district pilot alone cannot establish statewide skill.
3. **Decision rule proposed for review.** Before promotion, agree the cost of misses, false alarms and acceptable errors with groundwater officers. Require at least one complete annual cycle of same-day paired outcomes across wet and dry conditions. Reapply the baseline and terrain tests. Require a benefit over the published forecast with a paired block interval below zero, no deterioration in interval score, and explicit reviews for deep, hard-rock and low-coverage groups. Repeat the independent check. Withhold unsupported groups. These are proposed gates, not achieved results or an official standard.

## Reproduce

Use this commit and its data vintages in a separate checkout. The [run record](../../reports/mandal_trial.json) lists input fingerprints and package versions. The reference run used Python 3.11, scikit-learn 1.6.1, NumPy 1.26.4 and pandas 2.2.3. Rolling predictions and paired tables stay under `data/raw/experiments/mandal_trial`. The series comparison is `by_series.csv` and the large-miss list is `review.csv`. The replay and cross-network tests require earlier commands in this sequence.

```sh
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python3 phase3_levels/train_multihorizon.py --json-out /tmp/mandal-horizons.json
python3 phase3_levels/mandal_trial.py
python3 phase3_levels/score_mandal_trial.py
python3 phase3_levels/replay_mandal_forecast.py
python3 phase3_levels/interval_trial.py
python3 phase3_levels/mandal_depth_sensitivity.py
python3 phase3_levels/mandal_risk_trial.py
python3 phase3_levels/experiment_forecast_bias.py
python3 phase3_levels/build_forecast_reliability.py --calibrate
python3 phase3_levels/build_forecast_reliability.py
python3 phase3_levels/validate_cross_network.py
python3 phase3_levels/mandal_network_trial.py
python3 phase3_levels/mandal_miss_review.py
python3 phase3_levels/field_pilot.py --check
python3 phase3_levels/validate_phase0.py
python3 -m pytest -q
```

The live weekly pipeline separately runs [the monitoring job](../../phase3_levels/build_mandal_monitor.py) after the publication ledger. It appends eligible issues, verifies previous fingerprints and tracks version, issue lead, season, depth, district and source. Do not backdate trial entries. A new candidate specification requires a different version. Forecast archives preserve predictions. Scores may change if the observation archive is revised.
