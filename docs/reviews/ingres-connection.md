# INGRES assessment connection

## Public check on 28 December 2026 (IST)

The [Central Ground Water Board assessment page](https://cgwb.gov.in/en/ground-water-resource-assessment-0)
identifies IN-GRES as its assessment platform. [CGWB's published IN-GRES description](https://cgwb.gov.in/cgwbpnm/public/uploads/documents/17482455401275100516file.pdf#page=35)
names `ingres.iith.ac.in`. The system resolver returned NXDOMAIN for both A and AAAA records for
that host. Both `iith.ac.in` and `cgwb.gov.in` resolved. Neither the dashboard nor its existing
public AP query reached HTTP. Direct HTTPS to the CGWB assessment page timed out.
The indexed [Andhra Pradesh report](https://cgwb.gov.in/cgwbpnm/public/publication-detail/1816)
is titled 2025 and issued in 2026. Its issue date cannot establish a new assessment year.
No equivalent public replacement for the two years of unit-level rows was verified.

The 21 December receipt retained 2025–2026 with 2024–2025 for comparison.
The assessment equals the one in the last successful receipt on 30 October (revision
`eda67a6`). Both receipts' output hashes checked out. The saved assessment has 688 units
and 664 matched boundaries. The historical file has no section-level fetch timestamp.

## Recheck without publishing

From the repository root run `python3 -B phase3_levels/fetch_field_signals.py --probe-ingres`.
It makes only the public assessment queries and prints a JSON receipt. It writes no data.
Exit 0 means the response passed validation. Exit 1 means retained or unavailable.
Keep the existing HTTPS host until DNS returns or CGWB publishes a verifiable replacement.
Check any migration against both the public dashboard and the AP state and district responses.

The weekly field step already calls this fetcher. The normal run still emits the existing
`sections.assessment.status`, `assessmentYear` and output hash. Read the section status even if
the overall run succeeds. A failed source produces a partial receipt. The read-only probe
does not update the site's receipt.

| Section field | Meaning |
| --- | --- |
| `status` | `refreshed` passed validation, `retained` kept the prior assessment after failure, `unavailable` has no data, `kept` skipped this source |
| `checkedAt` | UTC time of the attempt, omitted on a skipped check |
| `fetchedAt` | UTC time saved with a successful download, null for older files without this field |
| `fresh` | True only for a successful download in this run |
| `year`, `previousYear` | Published assessment and comparison years |
| `vintageChanged` | True only when a successful download advances an existing assessment year |

Only an empty state list allows looking for an earlier latest year. Both consecutive years
must pass validation. If rows include a year it must agree with the request. Without an
echoed year, the request parameter identifies the year and identical unit sets across years
are rejected. Volume checks allow for rounding to 0.1 hectare-metres. Recheck the response
schema and coverage after service recovery, particularly if AP boundaries change.
