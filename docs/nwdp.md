# Historical wells, irrigation coverage and a remote check

**28 December 2026 edition** · [Example mandal](https://prucodes.github.io/ap-groundwater-fusion/mandals/ap-temp-mandal-east-godavari-rajanagaram-144/#wells-and-canals) · [Validation](https://prucodes.github.io/ap-groundwater-fusion/methodology/#archive-check) · [Source ledger](https://prucodes.github.io/ap-groundwater-fusion/readiness/#sources)

These three National Water Data Portal releases are dated snapshots. The application keeps them separate from the monthly APWRIMS record, current alerts, agriculture classifications, the published forecast and the weekly research model. No raw station files or individual coordinates are included. The archive can show how local depths varied before the current series began. Network composition and coverage vary. Never splice the two curves.

## What is included

[AP Ground Water Department monthly observations](https://nwdp.nwic.gov.in/en/dataset/andhra-pradesh-gw-sf) span May 2002 to May 2026 with gaps. The final month has partial coverage. The August 2026 file contains 253,007 records from 1,818 well IDs. The following exclusions are sequential.

| Screen | Rows set aside | Reason |
| --- | ---: | --- |
| Depth | 4,433 | Missing or nonnumeric depth, depth outside the open interval (0, 60) m or depth greater than the listed positive well depth. This can exclude real deep conditions. |
| Statewide repetition | 1,707 | January 2025. At least half of the comparable screened IDs exactly repeat the previous calendar month, so the entire month is suspect. Individual repeats in other months remain eligible. |
| Location | 87,046 | Require stable coordinates and block, a point strictly inside just one outline, and a normalized block name matching that outline or a reviewed alias. Ambiguous and unmatched locations require review. |

The 159,821 retained rows cover 1,149 well IDs at 1,118 distinct coordinates in 465 prototype mandals. Missing matches in 205 mandals do not imply missing groundwater. Each location contributes a monthly median over IDs, then each mandal takes the median across reporting locations. Coordinate rounding can combine different wells. Months based on one site are labelled. A higher numerical depth indicates a lower water table. Users can inspect each recorded month and download the local series.

The Central Water Commission published [canals](https://nwdp.nwic.gov.in/en/dataset/canal) and [command areas](https://nwdp.nwic.gov.in/en/dataset/water-resource-project) on 17 November 2025. The Andhra Pradesh filter yields 6,791 line features and 80 major or medium project areas, including 22 marked ongoing. After clipping, 562 outlines contain mapped linework and 578 have positive project overlap. Project polygons are united before calculating percent overlap in a local equal-area projection. Touching a corner contributes zero length. Touching only a boundary contributes zero area. Drawings are simplified after calculation. Tiny overlaps may reflect approximate outlines. The maps omit some projects and cannot establish current service, cultivated share, flow or delivery. Verify outlet links and metered volumes before making any delivery claim.

## How well did forecasts track the same wells?

We compared three-month changes from the [existing chronological experiment](reviews/mandal-model-assessment-2026-12-28.md) with changes from the same well IDs at both endpoints. We took medians within each coordinate and then across coordinates, retained a unique matching state series and required at least three distinct repeated locations. Historical fitting ended by the forecast origin. The comparison is retrospective. It does not reproduce the exact data available on each publication day. Only 23 target months between January 2024 and May 2026 had eligible pairs.

| Group | Mandal-months | Parallel model MAE | No-change MAE |
| --- | ---: | ---: | ---: |
| All qualifying cases in 174 mandals | 3,559 | 1.70 m | 2.13 m |
| Origin at least 20 m deep | 289 | 4.23 m | 5.08 m |
| At least some command overlap | 3,194 | 1.65 m | 2.04 m |
| No mapped command overlap | 365 | 2.16 m | 2.94 m |
| October to December | 639 | 2.33 m | 2.72 m |

MAE is the average absolute error in **change**, in metres. The historical blend replay scored 1.98 m and the direct estimator 2.00 m on the same 3,559 comparisons. Neither is an issued forecast. Among 2,807 changes of at least 0.5 m, the candidate predicted the correct direction in 79.2%. It also predicted an average 0.46 m more deepening than measured. Groups overlap, coverage is selective and neighbouring places and successive months share conditions. The mapped groups differ in many ways. The contrast cannot identify the effect of irrigation.

The state archive and APWRIMS may draw on the same wells. [The earlier CGWB comparison](../reports/mandal_network_trial.json) used another network and different years. There the candidate's change error exceeded no change, 2.10 versus 1.86 m. These results are insufficient for promotion. [Full NWDP results](../app/data/nwdp_check.json) include the one-or-more-location sensitivity and season splits.

## Continuing without site visits

1. Preserve both forecasts before results arrive. Score the same origin, target and source series against newly reported monthly readings. Keep different issue dates separate. Track bias, absolute error, misses over 5 m and 80% interval coverage by season, initial depth, district and coverage. Score withheld forecasts too.
2. Request anonymised monitoring histories and a well crosswalk from CGWB and the state. Exclude sites shared with model inputs or with unknown independence. Check instrument metadata, changes of measuring point, monthly reporting windows and pumping flags. Hold out whole stations, districts and years. Where lawful, obtain readings already collected by district officers, with their original dates, before commissioning visits.
3. Repeat the rolling and district holdout studies. Test additions one at a time on identical cases using only data available by each origin, including actual release dates. Use canal geography for stratification until there is prospective evidence for a predictive role. Satellite rainfall, surface water and soil wetness can flag implausible patterns. They cannot establish a local depth.
4. Continue through wet and dry seasons. Examine the largest disagreements before considering promotion, especially in deep areas. A remote check cannot independently resolve a specific well's identity, pumping conditions or reference elevation without reliable external records.

## Reproduction and refresh

Use the edition of this repository containing this study, in a separate checkout. Install the dependencies in requirements.txt plus the versions in the [research record](../reports/mandal_trial.json). The [download register](../phase3_levels/data/nwdp_sources.json) pins official URLs, dates and hashes. A changed upstream file stops the build. Inspect any new edition, update the register after review, and rerun all steps, including the active manifest builder when publishing a new weekly edition. Source credits follow the [NWDP policy](https://nwdp.nwic.gov.in/en/footer/copyrightPolicy).

```sh
python3 phase3_levels/build_nwdp.py --download
# If data/raw/experiments/mandal_trial/blends.csv is absent, first reproduce
# the rolling, scoring and replay commands in the assessment above.
python3 phase3_levels/validate_nwdp.py
python3 -m pytest -q tests/test_nwdp.py
python3 phase3_levels/validate_phase0.py
```

Both builders accept --folder for an existing verified cache. The three inputs are monthly.csv, canal.zip and cwc.zip. Keep downloads outside the published data directories. If a geometry or identity changes, rebuild the spatial matches and review any coverage changes before publication.
