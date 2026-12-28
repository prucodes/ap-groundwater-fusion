# Authorized crop bookings and canal deliveries

## Evidence and limits

Both feeds remain **unconfigured**. No department export, approved delivery crosswalk or public field measurements were imported. On 28 December 2026 UTC, anonymous HTTPS GETs to the documented APWRIMS [crop-sown](https://apwrims.ap.gov.in/mis/cropsown), [crop-stress](https://apwrims.ap.gov.in/mis/cropstress) and [reservoir](https://apwrims.ap.gov.in/mis/reservoir) pages each returned HTTP 200 and 26,595 bytes of HTML. A restricted same-site GET browser check rendered no usable text on any of them. It could not independently confirm the login requirement recorded in the [project review](../agriculture_monsoon_source_readiness.md).

[NIC Andhra Pradesh](https://ap.nic.in/en/publication/presentation-of-state-centre/) describes e-Panta crop booking. [Anakapalli Agriculture](https://anakapalli.ap.gov.in/agriculture/) describes crop registration and canal coverage. Neither provided a verified feed for these observations in the checks. The repository's press-reported sowing coverage, satellite indices, irrigation shares and crop scenarios cannot supply bookings. APWRIMS headworks flows and the seasonal estimates in `canal_releases.json` cannot establish water received at field inlets. Command coverage, allocation schedules and reservoir releases cannot supply this measurement either.

## What the departments must supply

Obtain approved, disclosure-checked **aggregate** exports through an authenticated departmental handoff. These templates define the local exchange format. They make no claim about the departments' native schemas.

* Agriculture supplies e-Panta registered hectares by mandal, crop and season, with observed sowing windows or stage only where recorded.
* Water Resources supplies volumes actually metered at field inlets, summed over disjoint fields by mandal, canal and command area. The department must reconcile meters and fields to those groups, account for shared commands and provide a versioned mapping reference. Exclude all upstream-only gauges and inferred allocations. A recorded zero requires actual meter evidence.
* Both supply the approved mapping to the APWRIMS mandal UUID and LGD code, the export control totals and the actual time that revision became available. Upstream custodians must verify provenance, permissions, units, mapping vintage and coverage before placing files. Checksums detect mismatched bytes. They cannot authenticate an issuer or determine whether a claimed measurement is genuine.

Never provide raw records, names, phone numbers, Aadhaar, farm or parcel identifiers, coordinates, credentials or free text. Suppress sensitive groups upstream, including cases where several fields identify a person. The local minimum of two distinct fields per row only excludes singleton fields. It gives no privacy guarantee.

## File contract

Use the blank [crop CSV](crop_booking.csv) and [control JSON](crop_booking.json), or the [delivery CSV](canal_delivery.csv) and [control JSON](canal_delivery.json). Keep both filenames per feed. Each pair covers one completed period. Stage the CSV first and publish its control JSON last in an approved, access-controlled directory outside the repository. Never place populated files here.

* Keep the exact UTF-8 CSV header, order and width. All dates are YYYY-MM-DD. Codes are case-sensitive identifiers of up to 64 ASCII letters, digits, dots, underscores or hyphens starting with a letter or digit. Use consistent codebook casing. Quantities are ungrouped decimals with up to six fractional digits.
* Keep the template's fixed `source`, `measure`, `grain` and `unit`. Set `exportId` to the department's immutable release or revision ID and `crosswalkId` to the approved mapping version. Map every key in `sourceFields` to its original field code or approved crosswalk column. Use JSON null only for a missing optional crop column and leave all its CSV cells empty.
* Set inclusive `periodStart` and `periodEnd` in India local calendar days. Set `availableAt` to the source release time, with seconds and Z or an explicit UTC offset. It must follow the close of the last day in India and cannot be in the future. Never substitute download time. Split exports with different release times or use the documented release time of a complete batch.
* Supply a positive integer `rowCount` excluding the header and lowercase `sha256` of the exact CSV bytes from the trusted export process. Do not derive controls from a potentially partial incoming file.
* Each row carries `sourceSeriesId` and `mandalLgdCode` as strings and `fieldCount` as the count of distinct contributing fields. The ID must be the APWRIMS mandal UUID already used by this project. The importer checks both identifiers against the unique pairs in `app/data/water_context.json` under `rainfall.mandals`. This file supplies identity only. A missing or ambiguous mapping rejects the entire drop. Never infer a match from names or boundary positions.
* Bookings have one row per UUID, `cropCode`, `season` (kharif, rabi or summer) and `seasonYear` (four-digit start year, period-end year or preceding year). `bookedAreaHa` must be positive. Supply both `sowingStart` and `sowingEnd` or neither, and both `observedStage` and `stageObservedOn` or neither. All must fall in the observation window. Leave unknown or mixed stages blank. Booking area is a snapshot. Never sum successive snapshots.
* Deliveries have one row per UUID, `canalId` and `commandAreaId`. `deliveredVolumeM3` is the nonnegative interval total in cubic metres measured at the field inlets. No rate conversion or apportionment takes place. Missing rows mean unknown, including when a field group was suppressed.

## Integration

Run one writer per feed on the private ingestion host, after the approved drop and a validated water-context identity refresh. The importer uses the Python standard library. Configure either feed independently or both.

```sh
python3 phase3_levels/import_agriculture_inputs.py \
  --crop-booking-dir /approved/inbox/crops \
  --canal-delivery-dir /approved/inbox/deliveries
```

For an existing scheduler, set `AP_CROP_BOOKING_DIR` and/or `AP_CANAL_DELIVERY_DIR` to those local directories and run the same command without flags. Flags override environment values. There is no network request, embedded credential, schedule or public publication step. Each unconfigured feed reports `not configured` and does nothing. Exit 0 includes skipped and identical drops. Exit 1 means at least one configured feed failed. Read the per-feed status, since a valid sibling may have succeeded.

Read the independently replaced, Git-ignored files `data/private/agriculture/crop_booking.json` and `data/private/agriculture/canal_delivery.json` on the private host. Each contains `contractVersion` (1.0.0), `kind`, UTC `importedAt`, the complete control record in `provenance`, and `rows` with the CSV keys, numeric quantities and counts, and nulls for missing optional values. The source series is the mandal UUID. Retain the remaining grain keys when joining to avoid multiplying observations. Recheck UUID and LGD uniqueness in the consumer.

Use `provenance.periodStart`, `periodEnd` and `availableAt` independently of `importedAt`. For historical analysis require availability by the decision time and preserve the version actually known then. Each top-level JSON holds the latest accepted snapshot. Preserve the approved original export and its control file separately. Identical replays preserve import time. Revisions need a new export ID, later availability and all existing aggregate keys for that period. Delivery periods cannot overlap except for revisions. New periods may change coverage. No statewide completeness or freshness is inferred. A failed refresh leaves the prior file and dates intact. Keep missing feeds disconnected and retained values visibly dated.

## Private replay

With directory environment variables configured, the weekly runner invokes the importer and then `python3 phase3_levels/agriculture_trial_inputs.py`. Run the latter with the same directory variables for private manual drops. It preserves accepted snapshots beneath `data/private/agriculture/history`. No feed is configured on the public runner. Keep all private files out of Git and public build directories.

The private function `as_of(kind, month, cutoff)` accepts a YYYY-MM month and an offset-aware datetime. It selects a full local calendar month by the source UUID, after the month closes and after **both** publication and import. Revisions keep their availability dates. A late import cannot improve a historical score. An absent observation remains absent. Confirmed inlet deliveries are in cubic metres. Crop areas in hectares remain split by season, year and crop. The importer verifies the UUID and LGD crosswalk before this stage. Neither series feeds a public model. Evaluate each in a new time-separated experiment after coverage and disclosure review.

An approved downstream adapter is still needed before any use in the app. Do not expose private files, change global readiness on command success, infer individual farm receipt, or convert volume to a crop water depth without verified matching area and timing.

```sh
python3 -m pytest -q tests/test_import_agriculture_inputs.py tests/test_canal_releases.py tests/test_water_context.py
```
