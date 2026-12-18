"""Pull APWRIMS mandal-level monthly groundwater-level history (the training labels).

Walks the location hierarchy (state -> districts -> mandals) and calls the
/api/v2/gwlevels/chart endpoint per mandal for 2014-06 .. 2026-05, writing one
row per (mandal, month): district, mandal, uuids, date, level_mbgl.

No authentication is required: these endpoints back the public MIS dashboard and
answer requests carrying no Cookie header (verified 2026-08-28). APWRIMS_COOKIE is
optional and only needed if the portal later starts gating them.

Use only where access is permitted — technically open is not the same as
authorised to bulk-harvest. This is an authorization-pending research sample, not
official data, and the run is rate-limited on purpose.
"""
import json, os, ssl, sys, time, urllib.request, urllib.error, http.client, csv, datetime
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "apwrims")
os.makedirs(OUT, exist_ok=True)

AP_STATE_UUID = "6f86292b-dd9a-4987-bb8f-c3940263b349"
BASE = "https://apwrims.ap.gov.in"
# Verified 2026-08-28: these endpoints serve the public MIS dashboard and require
# NO authentication — a request carrying no Cookie header at all returns the full
# series. The cookie a browser sends here is analytics only (_ga / _clck), not a
# session token, so there is nothing session-shaped to keep fresh.
#
# APWRIMS_COOKIE therefore stays OPTIONAL: set it only if the portal later starts
# gating these endpoints. It is still read from the environment and never
# hard-coded. Access being technically open is not the same as being authorised to
# bulk-harvest: this remains an authorisation-pending research sample, not official
# data, and the polite crawl delay below is deliberate.
COOKIE = os.environ.get("APWRIMS_COOKIE")
# End date defaults to the current month so a refreshed cookie actually pulls
# newly published months; pin it with APWRIMS_END (YYYYMM) to reproduce a run.
SDATE = os.environ.get("APWRIMS_START", "201406")
EDATE = os.environ.get("APWRIMS_END", datetime.date.today().strftime("%Y%m"))
RECEIPT = os.path.join(HERE, "..", "data", "refresh_receipts", "apwrims.json")


def write_receipt(history_path, status, receipt_path=RECEIPT):
    receipt_path = os.fspath(receipt_path)
    with open(history_path, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    prior = {}
    try:
        with open(receipt_path) as handle:
            prior = json.load(handle)
        if not isinstance(prior, dict):
            prior = {}
    except (OSError, ValueError):
        pass
    fetched = now if status == "refreshed" else prior.get("fetchedAt") if prior.get("historySha256") == digest else None
    counts = stored_month_counts(history_path)
    receipt = {"source": BASE + "/api/v2/gwlevels/chart", "status": status, "checkedAt": now,
               "fetchedAt": fetched, "latestPeriod": max(counts) if counts else None,
               "historySha256": digest, "rowCount": sum(counts.values()),
               "authorizationStatus": "research_pending", "scope": "sample_probe" if status == "checked_no_new_month" else "monthly_history"}
    os.makedirs(os.path.dirname(receipt_path) or ".", exist_ok=True)
    with open(receipt_path + ".tmp", "w") as handle:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
    os.replace(receipt_path + ".tmp", receipt_path)


def _tls_context():
    """Verified TLS only — no unverified fallback; a cert failure stops the run.

    Framework Python builds often ship with no CA file wired up
    (ssl.get_default_verify_paths().cafile is None), which fails verification
    against otherwise-valid hosts. Fall back to certifi's bundle: still fully
    verified, just a trust store that actually exists.
    """
    if not ssl.get_default_verify_paths().cafile:
        try:
            import certifi
            return ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            pass
    return ssl.create_default_context()


_ctx = _tls_context()


# Attempts per request, so one dropped connection no longer aborts the whole
# pull. (A response the portal truncates every time is not transient; the fix
# for that is asking for less, as main() does for the district list.)
ATTEMPTS = 4


def is_transient(error):
    """Worth retrying: a dropped or timed-out transfer, or a server-side 5xx.

    Never a TLS failure (verified TLS is the rule; a cert problem must stop the
    run) and never a 4xx (if the portal starts gating, that must surface).
    """
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500
    if isinstance(error, urllib.error.URLError):
        return not isinstance(error.reason, ssl.SSLError)
    if isinstance(error, ssl.SSLError):
        return False
    return isinstance(error, (http.client.IncompleteRead, ConnectionError, TimeoutError))


def post(path, payload, timeout=60):
    body = json.dumps(payload).encode()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Origin": BASE,
        "Referer": BASE + "/mis/groundwater/levels",
        "User-Agent": "Mozilla/5.0",
    }
    if COOKIE:
        headers["Cookie"] = COOKIE
    for attempt in range(1, ATTEMPTS + 1):
        req = urllib.request.Request(BASE + path, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
                return json.loads(r.read())
        except Exception as error:
            if attempt == ATTEMPTS or not is_transient(error):
                raise
            time.sleep(2 ** attempt)


def children(parent_type, child_type, loc):
    d = post("/api/locations/allChildrenForParentChildType",
             {"pType": parent_type, "cType": child_type, "loc": loc})
    # response: {parentUUID: [{locationName, locationUUID}, ...], ...}
    out = {}
    for _, lst in d.items():
        for x in lst:
            out[x["locationUUID"]] = x["locationName"]
    return out  # uuid -> name (deduped)


def chart(state_uuid, parent_uuid, loc_uuid, ctype, ltype):
    return post("/api/v2/gwlevels/chart", {
        "aggr": "SUM", "component": "GROUNDWATER", "summary": False,
        "sUUID": state_uuid, "pDate": "2018", "src": "AWS",
        "timePeriod": "LAST10DAYSHOULRY", "chartType": "stock", "source": "MANUAL",
        "lUUID": loc_uuid, "cType": ctype, "pUUID": parent_uuid,
        "sDate": SDATE, "eDate": EDATE, "view": "ADMIN", "lType": ltype,
        "format": "yyyyMM", "page": "MANUAL",
    })


def series_rows(resp):
    """{epochMillis: {gwLevel: x}} -> list of (YYYY-MM, level)."""
    rows = []
    if not isinstance(resp, dict):
        return rows
    for k, v in resp.items():
        try:
            ep = int(k)
            lvl = v.get("gwLevel") if isinstance(v, dict) else v
            if lvl is None:
                continue
            ym = datetime.datetime.utcfromtimestamp(ep / 1000).strftime("%Y-%m")
            rows.append((ym, round(float(lvl), 3)))
        except (ValueError, TypeError):
            continue
    return rows


MIN_RETAINED_FRACTION = 0.9
# Mandals to probe when checking whether a full crawl is warranted. Sampled
# across districts and reduced by max(), so one late-reporting mandal cannot
# make the run conclude there is nothing new.
PROBE_MANDALS = 5


def stored_month_counts(path):
    """{'YYYY-MM': mandal rows} from the stored history; empty if absent."""
    counts = {}
    if not os.path.exists(path):
        return counts
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            period = (row.get("date") or "").strip()
            if period:
                counts[period] = counts.get(period, 0) + 1
    return counts


def crawl_reason(stored_counts, portal_latest):
    """Why a full crawl is needed, or None when the stored history is current.

    The portal publishes monthly but a month keeps filling in after it first
    appears (mandals report late), so "we already have that month" is not
    sufficient — the month must also be as complete as the best month we hold.
    """
    if not stored_counts:
        return "no stored history"
    if not portal_latest:
        return "could not determine the portal's latest month"
    if portal_latest not in stored_counts:
        return f"portal has {portal_latest}, which is missing locally"
    reference = max(stored_counts.values())
    held = stored_counts[portal_latest]
    if held < reference:
        return (
            f"{portal_latest} is incomplete locally "
            f"({held} mandals vs {reference} in the fullest month)"
        )
    return None


def existing_row_count(path):
    """Data rows in an existing CSV (header excluded); 0 if absent."""
    if not os.path.exists(path):
        return 0
    with open(path, newline="") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def publish_refusal(new_rows, previous_rows, is_subset):
    """Why this pull must not replace the stored history, or None to publish.

    Guards the unattended weekly run against silently degrading a good history
    when the portal returns empties or the district walk dies part-way. A
    district-filtered run is a deliberate subset, so it is exempt.
    """
    if is_subset or not previous_rows:
        return None
    floor = int(previous_rows * MIN_RETAINED_FRACTION)
    if new_rows < floor:
        return (
            f"Refusing to publish: pulled {new_rows} rows but the stored history "
            f"has {previous_rows} (floor {floor})."
        )
    return None


# How many mandals a month the history already holds may lose in one pull: a
# couple of percent, never fewer than a handful, so a mandal the portal retires
# or re-keys passes while a month the portal is part-way through revising does
# not. On 16 Dec 2026 the portal served 4,769 fewer readings (5.1%) with no
# error; the total-row floor let that through, and the Monsoon Watch would have
# compared 582 mandals instead of 612.
MONTH_SHRINK_FRACTION = 0.02
MONTH_SHRINK_MIN = 5


def shrunk_months(previous_counts, new_counts):
    """[(month, held, pulled)] for held months that lost more than the slack."""
    shrunk = []
    for period, held in sorted(previous_counts.items()):
        pulled = new_counts.get(period, 0)
        if held - pulled > max(MONTH_SHRINK_MIN, held * MONTH_SHRINK_FRACTION):
            shrunk.append((period, held, pulled))
    return shrunk


def month_refusal(previous_counts, new_counts, is_subset):
    """Why this pull must not replace the history, judged month by month.

    The total can hold steady while months the history already has lose
    mandals, since a new month adds about as many rows as a revision takes
    away. Keeping last week's history costs a week at most; publishing a
    shrunk one silently narrows every comparison built on it.
    """
    if is_subset or not previous_counts:
        return None
    shrunk = shrunk_months(previous_counts, new_counts)
    if not shrunk:
        return None
    worst = sorted(shrunk, key=lambda m: m[2] - m[1])[:5]
    detail = ", ".join(f"{period} {held}->{pulled}" for period, held, pulled in worst)
    return (
        f"Refusing to publish: {len(shrunk)} month(s) already held came back with "
        f"fewer mandals ({detail})."
    )


def probe_latest_period(ap_districts):
    """Newest month the portal is serving, from a small sample of mandals.

    A few chart calls instead of ~670, so the weekly job can decide whether the
    full crawl is worth making. Sampled across districts and reduced by max(),
    because any single mandal may simply be a late reporter.
    """
    latest = None
    for duuid in list(ap_districts)[:PROBE_MANDALS]:
        try:
            mandals = children("DISTRICT", "MANDAL", [duuid])
            if not mandals:
                continue
            muuid = next(iter(mandals))
            periods = [ym for ym, _ in series_rows(chart(AP_STATE_UUID, duuid, muuid, "MANDAL", "MANDAL"))]
            if periods:
                candidate = max(periods)
                latest = candidate if latest is None else max(latest, candidate)
        except Exception as e:  # a probe failure must not block the real crawl
            print(f"  [warn] probe {duuid}: {e}")
    return latest


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None  # optional: district-name filter
    # Ask for Andhra Pradesh's districts only. The all-states form of this call
    # returns ~5 MB, and on 2026-09-18 the portal cut it off part-way (65-81 KB)
    # on every attempt, from GitHub's runner and locally alike, so the whole pull
    # failed. The AP-only form is 2.5 KB and returns the same 28 districts,
    # checked against the district UUIDs in the stored history.
    raw = post("/api/locations/allChildrenForParentChildType",
               {"pType": "STATE", "cType": "DISTRICT", "loc": [AP_STATE_UUID]})
    ap = {x["locationUUID"]: x["locationName"] for x in raw.get(AP_STATE_UUID, [])}
    if not ap:
        sys.exit("APWRIMS returned no Andhra Pradesh districts; the stored history is untouched.")
    print(f"AP districts: {len(ap)}")

    out_path = os.path.join(OUT, "apwrims_gw_history.csv")

    # The portal publishes monthly but the weekly job runs ~4x a month, so most
    # runs have nothing to fetch. Probe a few mandals first and skip the ~670
    # crawl when the stored history is already current — far politer to a
    # government server. A district filter or APWRIMS_FORCE=1 always crawls.
    if not only and os.environ.get("APWRIMS_FORCE") != "1":
        stored = stored_month_counts(out_path)
        portal_latest = probe_latest_period(ap)
        reason = crawl_reason(stored, portal_latest)
        if reason is None:
            print(
                f"Up to date: portal's latest month ({portal_latest}) is stored in full "
                f"({stored[portal_latest]} mandals). Skipping the full crawl; "
                f"set APWRIMS_FORCE=1 to override."
            )
            write_receipt(out_path, "checked_no_new_month")
            return
        print(f"Crawling: {reason}.")
    # Write to a temp file and only swap it in on success. Streaming straight
    # into out_path means any mid-run failure (network drop, CI timeout) leaves
    # a truncated history behind — which matters now that this runs unattended.
    tmp_path = out_path + ".tmp"
    n_rows = 0
    with open(tmp_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["district", "district_uuid", "mandal", "mandal_uuid", "date", "level_mbgl"])
        for i, (duuid, dname) in enumerate(sorted(ap.items(), key=lambda x: x[1]), 1):
            if only and only.lower() not in dname.lower():
                continue
            try:
                mandals = children("DISTRICT", "MANDAL", [duuid])
            except Exception as e:
                print(f"  [warn] mandals {dname}: {e}"); continue
            print(f"[{i}/{len(ap)}] {dname}: {len(mandals)} mandals")
            for muuid, mname in mandals.items():
                try:
                    resp = chart(AP_STATE_UUID, duuid, muuid, "MANDAL", "MANDAL")
                    rows = series_rows(resp)
                    for ym, lvl in rows:
                        w.writerow([dname, duuid, mname, muuid, ym, lvl]); n_rows += 1
                    time.sleep(0.15)
                except Exception as e:
                    print(f"     [warn] {mname}: {e}")
            f.flush()

    previous_rows = existing_row_count(out_path)
    refusal = publish_refusal(n_rows, previous_rows, is_subset=bool(only)) or month_refusal(
        stored_month_counts(out_path), stored_month_counts(tmp_path), is_subset=bool(only))
    if refusal:
        os.remove(tmp_path)
        sys.exit(f"{refusal} The existing history at {out_path} is untouched.")

    os.replace(tmp_path, out_path)
    if not only:
        write_receipt(out_path, "refreshed")
    delta = n_rows - previous_rows
    print(f"\nWrote {n_rows} rows ({delta:+d} vs previous) -> {out_path}")


if __name__ == "__main__":
    main()
