# Can we measure monthly pumping in hard-rock mandals?

**Decision on 28 December 2026. Keep the estimates out of both models.** These public sources support a screen for irrigation pressure. None identifies gross monthly groundwater withdrawals, and no independent monthly pumping series is available for calibration. A measured drop in well level can also reflect rainfall, recharge timing, geology, surface water, transfers and local pumping cycles. A test against water levels can evaluate usefulness for forecasting but cannot validate cubic metres.

## Where the signals disagree

The [19 mandals](../phase3_levels/data/monthly_pumping/study/monthly.csv) are exactly the intersection of mapped hard rock (at least 50%), a supported CGWB telemetry depth, an accepted annual assessment and a utility name lead in the [frozen coverage study](pumping-irrigation-wells.md). These are selected areas. The four below were selected after seeing their missed declines. Reported agricultural energy is in kWh per connected service for a fixed set of feeders. Positive change means water is deeper.

| Mandal | May to August CGWB fall | Matched feeders | June to August 2026 electricity | Mapped 2021 irrigated pixels in completed / ongoing commands |
|---|---:|---:|---:|---:|
| Ardhaveedu | 9.97 m | 11 | 373 → 537 | 0% / 15.4% |
| Darsi | 3.36 m | 4 | 285 → 681 | 96.7% / 0% |
| Veligandla | 3.04 m | 6 | 361 → 464 | 0% / 99.97% |
| Podili | 2.23 m | 5 | 278 → 423 | 2.0% / 0.1% |

The falls reproduce the [original cases](../phase3_levels/data/source_evidence/study/original_33.csv), using the same complete sites in May through August. The monthly panel uses each available pair of successive months, so it can include additional sites. Do not sum those medians to reconstruct an event.

- **Ardhaveedu.** Bollupalli fell 9.83 m by July, then 0.15 m in August. The largest monthly movement has no comparable July energy reading. A nearby well, Kakarla, fails the July continuity check.
- **Darsi.** The strongest rise in assessed electricity overlaps limited upstream flow. The [APWRIMS](https://apwrims.ap.gov.in/mis/reservoir) Nagarjuna Sagar right canal reported zero at all 29 dated July observations and 26 of 31 in August. The first positive August observation is on 27 August. Service boundaries, downstream travel time and deliveries remain unknown.
- **Veligandla.** Two sites fell 2.65 and 3.44 m. The command map lists the Veligonda project as ongoing. The project record has no usable same-day total outflow during May–August. Unknown outflow stays blank. A [reported Phase I opening](https://www.newindianexpress.com/states/andhra-pradesh/2026/Sep/01/veligonda-project-107-tmc-of-water-for-119l-acres-of-land) cannot establish local supply over those months.
- **Podili.** Only 1.2% of classified cropland in the archived season was labelled irrigated. No satellite cell meets the predominantly irrigated threshold. Averaging mixed pixels risks hiding localized irrigation.

## Additional check on repetitive readings

Darsi_3 reported exactly 8.43 m for 62 successive six-hourly readings between 11 August at noon and 26 August at 18:00. August still had 31 distinct readings, so the original test for very few unique values passed. Preserve the original missed event and treat its exact magnitude as uncertain. Repetition may reflect instrument limits, rounding or genuinely stable levels.

We added a conservative sensitivity check after observing this case. Hold a station-month when the existing repeated-adjacent-reading count is at least half its samples. Exclude differences touching a held month at either end. The [57 holds](../phase3_levels/data/monthly_pumping/study/repetition_holds.csv) are flagged across seven sites. In the [stricter comparison](../phase3_levels/data/monthly_pumping/study/sensitivity.csv), electricity scored 0.257 and the combined signal 0.180 across 48 comparisons in five areas. For the four priority areas the scores were 0.224 and 0.167 across 46 comparisons. The decision holds. Apply this extra screen only to future pressure research scoring. Keep every original forecast and historical evaluation.

An exploratory [daily cycle audit](../phase3_levels/data/monthly_pumping/study/well_day_cycle.csv) checked 24,915 date sequences at qualifying sites. Take the mean depth at noon and 18:00 minus the mean at 06:00 and the following midnight, within the source month. Require at least 20 complete sequences per station-month. Compare monthly station medians aggregated by mandal with assessed electricity. The within-month residual rank correlation was 0.076 over 67 pairs before the repetition hold. The time of pumping, instrument response and power schedules are unknown. This pattern cannot give pump run time. Reproduce with pump_cycles.py using the two pinned CGWB CSVs.

## Independent checks

We compared the signals on identical mandal-months in the [matched results](../phase3_levels/data/monthly_pumping/study/comparison.csv). Within each month containing at least three complete areas, rank each signal and the same-site median change, convert ranks to fractions and remove the monthly mean. The reported statistic is the correlation of those centred ranks. The combined signal averages the three centred ranks for assessed electricity, the water budget gap and the difference between irrigated and rainfed evapotranspiration. The latter two use the mapped irrigation classes. Months with constant values have tied ranks. Higher values mean better agreement with the order of declines. No predictor weights were fitted.

| Signal | Six areas, 59 comparisons | Four priority areas, 48 comparisons |
|---|---:|---:|
| Assessed agricultural electricity per service | 0.202 | 0.283 |
| Water budget gap | 0.125 | 0.141 |
| Low rainfall alone | 0.029 | 0.167 |
| Irrigated minus rainfed evapotranspiration | −0.037 | −0.067 |
| Equal combination | 0.140 | 0.173 |

Only 12 calendar months support this matched comparison. Removing one month at a time puts the six-area combined result between 0.052 and 0.282. This range describes sensitivity to the month removed. Repeated sites and shared seasons preclude treating the 59 pairs as independent trials. The [additional checks](../phase3_levels/data/monthly_pumping/study/checks.csv) use different intersections, report pooled Spearman correlations and also rank residuals after subtracting monthly means. They are descriptive. The 16 available year-on-year power pairs all coincided with a zero change in the main water budget gap, so that correlation is undefined. These are hindsight diagnostics of concurrent signals. They cannot support a May-issued August forecast.

## Sources and screening

1. **Evapotranspiration.** [FAO WaPOR v3](https://www.fao.org/in-action/remote-sensing-for-water-productivity/wapor-data/en), [monthly L1-AETI-M](https://data.apps.fao.org/gismgr/api/v2/catalog/workspaces/WAPOR-3/mapsets/L1-AETI-M/rasters), global grid at about 300 m. Read 95 version-pinned regional windows from January 2019 through November 2026, scale 0.1 mm, hold nodata and values outside 0–600 mm per month. Each receipt distinguishes source generation, object update and actual regional retrieval. Save the regional digest and version URL. Historical revisions downloaded in December do not prove that those values were available earlier.
2. **Irrigation and commands.** [ESA WorldCereal 2021, v1.0.0, CC BY 4.0](https://zenodo.org/records/7875105), tc-maize-main irrigation classification in three zones, one 2020–21 rabi season. Count native irrigated, rainfed and other classified pixel centres in each mandal and WaPOR cell. Weight ET by the number of relevant pixels and cosine of latitude. Use the [CWC project polygons](https://nwdp.nwic.gov.in/en/dataset/water-resource-project), prioritizing completed over ongoing where they overlap. Status belongs to that archived edition. Require 90% coverage by weight and 20 valid cells. Five of 19 have enough predominantly irrigated cells in November (at least 60% of a typical full cell, estimated by the 90th percentile of native counts). Test the outside-command portion separately. A pixel outside a mapped command may still receive tank or canal water.
3. **Rain and storage.** [CHIRPS v3](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global/), matched by boundary, mandal and district. Boundary 494 retained identical rings across the [Gudur district correction](https://github.com/prucodes/ap-groundwater-fusion/commit/6804902). Only this checked alias is accepted. Each month add rainfall to stored water, subtract actual ET including interception, count any shortfall in mm and carry up to 50 mm of surplus forward. Start with unknown storage in [0, 50] and hold results until both extremes give the same shortfall. Repeat with 0 and 100 mm capacity and with 75% effective rainfall. These are sensitivity choices. The main water balance showed no shortfall in all 12 priority cases in June–August 2026 despite falling wells. Unobserved runoff, irrigation timing and mixed pixels can hide demand.
4. **Power.** [APCPDCL](https://www.apcpdcl.in/agl-sales-report-FY-26.php) monthly assessments in million kWh. Use text tables with a matching internal period and a unique substation and feeder name within the retained rows. Keep Darsi Rural separate. Require plausible totals, positive connections and load, and agricultural sales no larger than input energy. Names are provisional leads. Keep identical feeder names across June 2025–June 2026, maximum service count at most 1.25 times minimum and at least three retained feeders per section. Freeze 38 pairs across six areas. The [52 reviewed entries](../phase3_levels/data/monthly_pumping/reviewed_scans.csv) use the fixed 26 pairs in the four focus areas, with page and row references for August and September. Hold incomplete groups and new scans. Never spread [southern quarterly totals](https://www.apspdcl.in/energy-accounting26-27.php) across months. Annual extraction estimates are selection context only.
5. **Project flows.** The [daily archive](../phase3_levels/data/monthly_pumping/canals/study.csv) covers 242 dates from 1 May to 28 December 2026. Of 1,210 potential readings, 1,001 passed, 30 had missing or inconsistent dates and 179 lacked a value. Use daily source timestamps on the relevant split for canal flows. Separately keep Veligonda total reservoir outflow. Report cusecs at a time, never sum along a flow path. Retain missing or stale reports separately from explicit zero. A reservoir observation cannot be allocated to mandals without outlet service and delivery evidence.
6. **Levels.** Use the existing [well identity and physical checks](pumping-irrigation-wells.md), monthly quality screen, observations farther than 250 m from the reference network and identical station codes in both months. This leaves comparisons in 18 areas. Addanki has no qualifying independent comparison. No new well measurement was substituted.

## Prospective rules

The daily source workflow records versioned WaPOR summaries, checks yesterday and today for project flow, and ingests verified central utility reports. Revised files and unsupported tables require review. The [prospective log](../phase3_levels/data/monthly_pumping/prospective/status.json) freezes each previous complete observation month once, only while still in the following month. If inputs are late, skip that issue. The first issue uses November 2026 signals available on 28 December. It has six potential electricity section comparisons and ten future well comparisons, including all four priority areas.

- Predict relative pressure using the change from the same month one year earlier. Compare against rainfall alone and the irrigated minus rainfed contrast. Score against the subsequent release of that observation month's electricity assessment only when no report was already listed or held at issue. This is a delayed proxy test.
- Compare with the change in median depth at each frozen station over the next full calendar month after issue (January versus December for this issue). Wait until the 15th of the following month and require every selected station. Keep incomplete outcomes pending. Record the first verified pairs with checksums. Compare ranks when at least four pairs are present. A separate frozen comparison ranks the latest available change in power up to two months older than the satellite month together with both satellite signals for groups sharing the same power period. Also check the outside-command signal.
- No automatic promotion. Review after a full seasonal cycle and again after another monsoon. Compare only simultaneous samples against rainfall, electricity alone and the existing operational baseline. Require skill on unseen periods, hard-rock declines and false alerts. A valid pumping-volume evaluation still needs independent metered withdrawal or calibrated pump discharge and run time on known service areas, lift and efficiency, and observations of competing irrigation supply. [Field evidence on energy conversion](https://www.sciencedirect.com/science/article/pii/S2352801X23001364) shows why applying a single factor to every well is unsupported. Both forecast streams remain independent.

## Reproduction

Run from a checkout of this study revision. The initial comparison uses the original CHIRPS and CGWB snapshots. New observations can change subsequent diagnostics. Use the versioned repository to recover the exact files. The historical raw satellite windows, PDF files, ESA TIFFs and APWRIMS payloads are external to the repository. The stored reductions, digests and station records suffice to recalculate the checks. Use a separate checkout when rebuilding the frozen study.

```sh
python3 -m pytest -q tests/test_pump_research.py
python3 phase3_levels/pump_analysis.py
python3 phase3_levels/pump_trial.py
```

To rebuild crop weights use pump_satellite.py with --zones pointing to the three extracted TIFFs and --commands pointing to the pinned CWC archive. The online collector uses the current FAO catalogue. A replacement generation creates a separate dated entry. Use pump_canals.py --archives with the saved dated response directories for the historical canal samples. Each adjacent JSON receipt contains the URL, retrieval time, size and HTTP status.
