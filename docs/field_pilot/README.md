# AP groundwater field pilot · partner handoff

**Proposed, for private evaluation only.** The [fixed plan](../../app/data/field_check.json) covers 42 observation slots and 58 private slots in ten mandals of Sri Sathya Sai and East Godavari. The [round template](round.csv) contains all 100 slots and no measurements. A slot is a proposed assignment. It does not establish that a well exists, is accessible or is independent.

## What the partner provides

1. Confirm participation, authority to measure, consent, the roster, the measuring protocol and the dates. Before reading, bind each slot to one physical well and retain the crosswalk locally. Check for duplicate physical wells. Confirm the labelled observation sites in person. Assign private slots in groups of at least three of the same type per village. Use villages already listed for that mandal. Stop for review if the field roster needs a different village, observation classification, date window or replacement well.
2. Independently check each well against the source networks and any data used for forecast fitting, calibration or verification. Record overlap using the codes below. Keep supporting records with the partner. The software cannot verify physical identity, permission, overlap, instrument quality or independence.
3. Supply the actual readings, including dry outcomes, using one UTF-8 CSV per district per round. Keep names, contact details, owner identities, GPS, photographs, local IDs, notes and signatures entirely outside this exchange. Agree acceptable errors, completeness and publication rules before interpreting comparisons. Keep the panel out of model development.

## Collect one round

Copy [round.csv](round.csv) outside the checkout. Keep only one district and the rows actually visited. Do not fill gaps or use the web download's example row. Keep the header and use a decimal point with at most two decimal places. Maximum file size is 128,000 bytes.

| Column | Required entry |
| --- | --- |
| round_date | Actual local visit date, YYYY-MM-DD, within one day of the scheduled round. Future visits are rejected using India time. |
| district, mandal, well_id, owner | Keep the template values. The P codes are anonymous slots. Owner records only the category private or observation. |
| village, well_type | Keep the observation assignments. For private slots copy a listed village in this mandal and choose dug, bore or piezometer. Keep both fixed. |
| mp_height_m | Height of the permanent mark above ground in metres, 0–5. Use the same mark each visit. |
| water_below_mp_m | Tape distance from mark to water in metres, or dry. Read twice to the centimetre. If readings differ by over 2 cm, take a third and use the median. The tool subtracts mark height once. Ground depth must be 0–1,000 m and within the known well depth. |
| hours_since_pumping | Elapsed hours before the reading, 0–9,999. Record actual rest time. Visits under six hours are excluded from depth comparisons even at dawn. |
| well_depth_m | Depth below ground in metres, positive and at most 1,000. Required when dry. Leave blank if unknown on a wet visit. A known depth applies across all rounds. |
| source_overlap | Use **none** only after the partner confirms exclusion from the source data. Use **yes** for overlap or **unknown** when uncertain. Blank or absent counts as unknown. Keep the classification consistent across the submitted history. |

The limits above are intake checks. Refer exceptional readings back for review without clipping them. The app's longer CSV header is also accepted with latitude, longitude, observer and note empty. It still requires the fixed slot assignments and needs an added source_overlap column for eligible comparisons.

The 13 dates are 1, 15 and 29 December 2026, then 12 and 26 January, 9 and 23 February, 9 and 23 March, 6 and 20 April, 4 and 18 May 2027. The published plan is dated **8 December 2026**. The first scheduled round predates that date. Earlier readings count only toward participation. Do not reconstruct missing rounds.

## Run locally from the repository root

Python 3.10+ with the standard library is sufficient. First inspect the plan, source membership and archive. This command reads no partner files.

```sh
python3 phase3_levels/field_pilot.py --check
```

For each run, pass **all** accepted district files to date together with the new submissions. Keep a versioned directory outside Git. The example assumes the private folders already exist and the output name is new.

```sh
python3 phase3_levels/field_pilot.py --output "$HOME/pilot/review-01.json" "$HOME/pilot/rounds/"*.csv
```

The command makes no network requests. It returns 0 for valid input, including pending results, and nonzero on failure. A single bad row rejects the batch. Errors use file position and line number where available. Fix the source in a new copy, remove superseded copies from the batch and rerun. Duplicate slots within a scheduled round fail even across files and adjacent days. No history is stored between runs. Retain original files and previous results separately. The output uses a private temporary file and a new hard link, so use a local filesystem supporting hard links. Omitting the output option prints JSON to standard output.

## Interpret the report

- Each slot has at most one visit per round. Exclusions are counted once in order of dry, pre-plan, overlap or unknown, then recent pumping. Dry wells are censored outcomes. Never substitute the bottom depth. Wet-only comparisons can understate stress. Review submitted counts against 100 visits per round.
- The proposed analysis waits for the calendar month to close. Take the median of eligible visits per well, then the median across at least **three distinct eligible wells** in a mandal and month. This minimum is a local analysis choice, separate from private-well grouping. The panel may differ from the official network in coverage, timing, geology and pumping. Missing or clustered wells can bias it. A panel median cannot establish mandal truth or individual-well accuracy.
- The tool pins the plan fingerprint, schedule and ten source IDs. It reads the existing ledger identity reconciliation and verifies each archived issue against the published SHA-256 list. Within each model version it selects the earliest issue strictly before the target month for that source. No live prediction, hand measurement, crop call, sensor or neighbouring forecast fills a missing target.
- Each mandal-month gets one vote per version. Never add version counts. Bias is forecast minus panel median in metres below ground. Positive means the forecast was deeper. Compare paired mean absolute error with repeating the same source's origin-month reading from the current observation archive, which may have been revised. Check the denominator for interval hits. A null comparison means no eligible matches. No verdict or change of status follows from a score.

The private scorer also verifies the research archive against the fingerprints in the [monitor](../../app/data/forecast_monitor.json). Scores under `research/` stay separate. All ten pilot mandals have experimental February 2027 forecasts in the first batch. The comparison forecast was published seven days earlier. No field measurements had been supplied as of 28 December 2026. A missing round stays missing.

## Integration boundary

Run privately after the refreshed V2 records, frozen archive and published ledger summary agree. Keep partner files out of **phase3_levels/data** because the weekly job stages that directory. The [existing field check](../../phase3_levels/build_field_check.py) automatically reads its own field_check folder and changes public status. Do not point it at this intake. Its well-offset test and the [crop satellite score](../../phase3_levels/score_field_calls.py) answer separate questions. This tool leaves both unchanged.

A future integration needs a restricted input location, a reviewed completeness and disclosure policy, and a separate aggregate-only export for the field-check page. Keep the local report private. Never publish row data or infer department approval. No workflow or page change is required for local use.
