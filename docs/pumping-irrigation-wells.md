# What we know about pumping, irrigation and well construction

Andhra Pradesh, 28 December 2026. This is a research archive. The public forecast and existing parallel experiments continue independently. Nothing in those models reads the new files.

## Where we have evidence

[Coverage for 670 mandals](../phase3_levels/data/source_evidence/study/mandal_coverage.csv) includes the mandal identifier, district, area share of mapped hard rock and fraction in mapped command areas. A hard-rock mandal has at least 50% mapped cover under the [previous definition](local-mandal-study.md). Fields refer to distinct populations and periods. Blank values mean unavailable or held for review.

| Measure | All 670 | 408 mapped hard-rock mandals |
|---|---:|---:|
| At least one construction-depth record in any of the four registers | 625 | 378 |
| At least one supported CGWB telemetry depth link | 101 | 74 |
| State manual well with depth | 449 | 278 |
| CGWB manual well with depth | 530 | 329 |
| State telemetry register with depth | 132 | 82 |
| Annual irrigation extraction estimate passing checks | 643 | 392 |
| Electrical geography name lead from either utility | 127 | 69 |

These counts do not measure water availability, pumping or representativeness. In particular, a depth elsewhere in a mandal cannot establish the depth at the forecast well.

## Matching construction depths

The [India Data Portal telemetry register](https://ckandev.indiadataportal.com/dataset/groundwater-level/resource/f78f7b15-f325-4c39-a291-f44ad4e95334) contains station codes and reported depths. The [CGWB telemetry catalogue](https://nwdp.nwic.gov.in/dataset/ground-water-level-telemetry-daily-cgwb-as-assam) has separate Andhra Pradesh files. The register query covered a bounding box, in bounded batches through row ID 30 million. The snapshot had 29.2 million telemetry rows nationwide. Area membership uses actual project polygons. These are records from related systems. Agreement helps identify a station but cannot independently validate its construction.

For each [candidate link](../phase3_levels/data/source_evidence/study/cg_links.csv), require a stable code with one metadata record, a normalized station label match, unique positions at four decimal places, and compatible observations on at least two dates. Compare the original signed observations for coincident timestamps on seven dates between November 2023 and April 2025. Remove conflicting and out-of-range observations. Reject discrepancies above 1 cm and construction depths shallower than the deepest accepted monthly water level. This leaves 134 candidates after holding 214 unmatched, two ambiguous, one with too few overlapping days and three depth conflicts.

We also tested all 570,287 valid, unique six-hourly observations at those 134 locations in the two archived CGWB files. Group by exact coordinates, label and time. Collapse exact duplicates, discard conflicting timestamps and keep negative readings strictly between −60 and 0 m before converting to positive depth. [Nineteen readings](../phase3_levels/data/source_evidence/study/bottom_conflicts.csv) exceeded reported well depths. Tiruvuru-PZ_1 had one such reading, and Tumukunta(bh)_1 at Hindupur had 18 across seven days. Hold both links pending review. The discrepancy could reflect a datum, instrument or construction issue. It does not establish which is wrong. The remaining 132 locations, 99 in mapped hard-rock mandals, had 3,290 coincident comparisons between registers with a maximum difference of 5 mm. Keep the raw and supported fields separate. Only supported_depth_m passes the link check.

The [33 original declines](../phase3_levels/data/source_evidence/study/original_33.csv) used 36 site-years. Fourteen have depth support, covering all contributing sites in 12 events, including eight of the 23 mapped-rock events. Sanapa_1 at Atmakur remains unmatched. The conflict at Chenna Kothapalli needs review. No outcome was discarded or relabelled.

For the [AP monthly archive](https://nwdp.nwic.gov.in/en/dataset/andhra-pradesh-gw-sf), require stable well IDs and metadata, a unique polygon, agreement with the block name or a reviewed alias, plausible construction depth and qualifying observations. Hold contradictions between levels and well depth. The separate AP manual register on the India Data Portal returned 711 entries all marked exactly 1 m. This entire field is excluded. [CGWB manual](https://ckandev.indiadataportal.com/dataset/groundwater-level/resource/06d6e79c-61ac-46bb-9e03-c7138911c619) and AP telemetry inventories are descriptive. Their construction records are not transferred to nearby wells. Multiple instruments at one point count once within each register. Neither the screened interval nor total pumping head follows from total depth.

## Extraction and agricultural power

The [retained IN-GRES assessment](https://github.com/prucodes/ap-groundwater-fusion/blob/eda67a6e134dcf3f7b10f7931535f9d82837293b/app/data/field_signals.json) for 2025-26 already existed in the project on 30 October 2026. Its assessment section matched the current snapshot. The public connection still failed DNS on 28 December. Units are hectare-metres annually, each equal to 10,000 cubic metres. We require a single matched assessment unit and district agreement, accepting the Tirupathi spelling. Allow at most 0.201 hectare-metres difference between the rounded total and components. Hold 12 inconsistent districts, eight multiple units, six unmatched and one component discrepancy. This is an annual assessment. Monthly metered water withdrawal remains unavailable.

[Southern utility accounts](https://www.apspdcl.in/energy-accounting26-27.php) separate metered and unmetered agricultural billing in Annexure 1. In July to September 2026 the metered component was 191.06 of 3,253.36 million kWh, about 5.9%. Validate the quarter against the period inside each workbook, and reconcile metered plus unmetered against billed energy. The [2023-24 page](https://www.apspdcl.in/energy-accounting23-24.php) points its third quarter to a 2024 file. Hold that duplicate and the second quarter with missing subdivision names.

The 12 retained quarters contain 46,143 rural agricultural feeder-quarter entries after requiring unique numeric IDs per period, valid nonnegative input energy and subdivision details. The output aggregates by electrical subdivision. Total received energy includes mixed loads. Link a name for investigation only if the district and subdivision match one place, the quarter has one such group and at least three feeders are present. No service boundary is inferred. Keep these apart from the [central utility series](local-mandal-study.md). None of the sampled telemetry metadata reported available discharge. We made no conversion from electricity to water.

## Irrigation

We retrieved selected [APWRIMS reservoir outlet](https://apwrims.ap.gov.in/mis/reservoir) observations on days 7, 14, 21 and 28 of May through August in 2024-26. The 24 named outlets span 12 systems. Of 1,152 possible readings, 1,060 had a matching local date and reported flow. That includes 580 explicit zeroes. Hold 45 date failures and 47 missing values. Preserve the original observation time and our actual retrieval time separately. These are rates in cubic feet per second at the outlet. Transfers between reservoirs and downstream deliveries are not additive.

The [Tungabhadra Board daily table](https://tbboard.gov.in/daily_000/daily_level_list.php) shows separate requests and reported discharges for 16 distributaries. Sampling days 7 and 21 of the same months gave 336 paired rows on 21 dates. Three pages lacked the canal table. No flow is assumed on those dates. Treat distributaries as system observations without assigning them to AP farms. The [annual board table](https://tbboard.gov.in/irrigation-wing/details-of-utilisation-of-water-during-the-years-from-1976-77-to-2020-21/) gives AP drawals separately. Its 2025-26 row stops on 14 October 2025. The [state SCADA archive](https://nwdp.nwic.gov.in/dataset/water-level-and-discharge-scada-hourly-andhra-pradeh) provides 650 station-days for the 1AV discharge channel in cubic metres per second through 18 August 2026. These are sparse delta readings. Counts accompany every median. Never sum overlapping channels or treat a daily median as a complete day's discharge volume.

## Availability and future use

The [daily job](../.github/workflows/groundwater_sources.yml) is scheduled at 15:17 UTC, 20:47 in India, subject to runner delays. It writes only in [watch](../phase3_levels/data/source_evidence/watch). The collector observes links, catalogue versions, archives, public outlet readings, the southern utility workbooks and monthly power reports. It records the existing weekly assessment receipt with its true status. A retained receipt is not a successful upstream refresh.

- [Availability log](../phase3_levels/data/source_evidence/watch/availability.csv) records checks and failed fetches. Poll JSON preserves the query, bytes, digest, source modification header when present, and first receipt of the exact file in this monitor. Compressed objects retain the normalized observations or metadata. Monthly PDFs require table review. The previous fiscal year’s southern workbooks and unchanged static archives are rechecked on Mondays. New listings and current-quarter workbooks are checked on daily runs.
- [First appearances](../phase3_levels/data/source_evidence/watch/first_seen.csv) separates catalogue entries, links, files, dates and outlets. A new date in a data file proves some rows had arrived, not that every station reported. The interval after the last successful check and through the first positive check bounds discovery, subject to source continuity. No lower bound is assigned at initial collection. HTTP modification dates do not prove public release. All historical downloads made today remain unavailable to earlier as-of tests unless independently supported.
- Use the aware UTC cutoff in evidence_watch.known, verify the saved object digest and inspect the latest attempt for failures, freshness and completeness. Source files that change require review before any research input promotion. The weekly forecast ledger remains independent. Score only after the target closes. Do not refit the 33 known outcomes.

The [input register](../phase3_levels/data/source_evidence/study/inputs.json) contains URLs, hashes and receipt times. Reproduction at this revision requires the project Python dependencies plus openpyxl 3.1, the original NWDP CGWB 2021-25 file at data/raw/nwdp/cg21.csv, and the exact files from that register under their recorded relative paths. Adjacent .json receipts carry url, bytes, status 200, retrieved and modified (HTTP Last-Modified). The dated study is frozen. A later API response may have different contents. Rebuild in an isolated checkout.

```sh
python3 phase3_levels/build_source_evidence.py /path/to/archived-inputs
python3 phase3_levels/evidence_watch.py
python3 -m pytest -q tests/test_source_evidence.py
```
