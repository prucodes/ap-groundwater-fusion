# Groundwater application review · 27 December 2026

> Historical snapshot. The [28 December assessment](mandal-model-assessment-2026-12-28.md) updates the forecast cutoffs, error estimates, display rules and GRACE-DA date.

The review started from [main at 1791baf](https://github.com/prucodes/ap-groundwater-fusion/commit/1791baf43c21f26d8e7882b3701112d57c494fec). The numbers below describe that edition and the fixes on this branch. Daily readings and weekly comparisons have different cutoffs.

**Use the application for briefings and to choose records for field checks.** The site remains a research prototype. Source-use approval, official geography, hydrological review and validation of crop and supply inputs are still open.

## What changed for readers

| Area | Finding and change |
| --- | --- |
| Welcome | Kept the existing Narada verse and tested the 20-second dissolve. Hover, focus and reduced motion let readers take longer. The quote can be reopened. |
| Overview and Mandal Map | The opening gives the field priority and links to the register. Four indicators lead to the dated map. The prototype label stays visible. The legend stacks on narrow phones. |
| This Week and digest | Daily recorders have a separate date. The weekly tally distinguishes revisions, neutral changes and unchanged values. The field-team link has an empty state. |
| Monsoon Watch | All 78 flagged records can be inspected. The first eight show initially. Four lack a boundary and would be missed in a map-only review. The text explains which readings the seasonal baseline uses. |
| Drought Watch | The map fades in without sliding a neighbouring mandal under the pointer. Changing layers updates the card colour in both themes. |
| Methodology | Six findings stay visible. Each opens its own supporting evidence. The lower half groups technical sections under four questions about sources, validation, planning and limits. Shared links open folded evidence. |
| Data Readiness | The ledger covers 14 sources in this edition. It distinguishes reference periods, fetch dates, retained data and missing verification. For the water and field feeds, a successful receipt must match the file timestamp and SHA-256 digest. |
| Agriculture, Rabi and cyclones | The field summary links to the assessment status. The Rabi page and digest use NOAA's supplied season label with its probability. The closed cyclone loop is labelled as archived. |
| Navigation and accessibility | Phone and keyboard search cover the main destinations, district sheets and mandals. Search loads on demand. The menu restores focus on dismissal. Added a skip link and fixed narrow-screen controls in Water Garden and Model Evidence Lab. |
| Reports and handouts | Fixed A4 previews on small screens and updated the [AMRUT 2.0 guidelines](https://amrut.mohua.gov.in/uploads/AMRUT_2.0_Operational_Guidelines.pdf) in both the film source list and its generator. |

On the local 375-pixel viewport, the default Methodology page height fell from 7,764 to 3,800 pixels. At 1,366 pixels it fell from 4,594 to 3,149. The measurements use the same viewport and motion settings with the technical details closed. Overview and This Week prioritise the order and interpretation of information. Their total lengths changed much less.

## Data checks

See the [mandal accuracy review](forecast-accuracy-2026-12-27.md) for corrected scores, deep groundwater and the first independent tests still due for the current model.

- The **weekly comparison** previously cut each movement list at 40. The drought source shows 46 worsening and 20 improving. The map, summary and complete lists now agree. The 11 headlines account for seven worse, two better, one contextual change and one same-period revision. The temperature change from 2.53 to 2.31 °C displays as −0.22 °C.
- The **monthly dataset** covers 670 prototype areas in 28 districts. There are 666 modelled areas, three measured-only areas and one boundary without a value. The 669 history series contain 92,803 rows, of which 87,960 are marked valid. November 2026 is the latest observation month. A modelled depth is an estimate.
- For **Monsoon Watch**, the [dated audit](../../reports/watch-source-audit.json) reproduced all 612 eligible series from the stored inputs and separately from raw history. Both comparisons had zero differences. The public APWRIMS charts for Rentachintala, Lingapalem and Khajipet matched the November snapshot within the audit tolerance. These three samples do not certify other places.
- The published **NOAA climate index** matched. The CHIRPS directory listed the November 2026 file. This check did not re-download or validate historical raster pixels. The GRACE-DA valid period is missing despite a recorded fetch. The TerraClimate reference is for 2025.
- The full and summary **sensor files** agreed on 1,542 of 1,745 stations reporting within the collection window on 27 December. The water receipt matched the output for gauge rain and soil through 25 December and reservoir storage on 27 December. The weekly comparison is dated 21 December and the drought window ends 19 December.
- The 21 December field receipt recorded fresh weather and vegetation. It **retained the 2025–26 INGRES assessment** after a failed request. The public INGRES host also failed DNS resolution during this review. The UI keeps the older reference year visible and labels the failed refresh.
- Two **NIDM document links** failed certificate validation from the review machine and the Catch the Rain site timed out. These are background references in the film transcript. Their citations remain in place. Recheck availability from the deployment network. The AI Living Labs site responded on retry. Successful HTTP responses establish reachability only.

## How the application was checked

The static build produced 961 public route paths. The HTML scan checked internal paths, fragment targets, duplicate IDs and local asset references. All 60 linked PDFs were present after printing. The brief contained nine pages. Each of the other 59 PDFs fit one page, including both languages for all 28 districts.

The Chromium sweep sampled 44 routes at 320, 375, 768 and 1,366 pixels. Each parameterised page family used a representative place. The sweep included redirect paths, the presenter, downloads, 3D, film and field-report views. No page exception or horizontal page overflow was detected across the 176 visits. External tiles were blocked for this layout check. A dark-mode sweep exposed three additional problems when the desktop sidebar returned at 881 pixels. The constituency table now scrolls within the brief, A4 pages fit the available column and the model lab stacks its controls after the full list of mandals loads. The follow-up checked all 44 samples at 13 widths from 320 to 1,366 pixels. All 572 checks passed without a page exception, horizontal page overflow or horizontal scrolling inside a sheet preview.

The separate browser suite exercises interactions, both themes, reduced motion, print, charts, search, local reports and map layers.

The live deployment check covered the existing public pages and assets, including all 60 published PDF URLs and the three generated film manifests. The static preview uses local fallbacks for the weekly, methodology and garden films. Their deployment-only video renders were not regenerated. The hosted static edition excludes the server-side AI endpoint. This review did not exercise a private authenticated feed or submit any field reports.

## Before operational use

1. Restore or replace the INGRES connection with a verified source. Keep the reference year and retained status visible until a successful refresh.
2. Resolve source identities and missing or shared boundaries before relying on geographic totals. Confirm the GRACE-DA observation period with the publisher.
3. Validate field thresholds and weak crop predictions against actual observations. Crop bookings, growth stage and canal delivery at the field remain outside the connected evidence.
4. When the next weekly refresh lands, check the new comparison counts against the drought summary. Regenerate the comparison and its source receipt against that edition if a branch conflict arises.
