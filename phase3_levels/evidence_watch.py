"""Observe public sources independently. No model or published-app file is ever written."""

import argparse
import calendar
import datetime as dt
import gzip
import hashlib
import io
import json
import re
import ssl
from pathlib import Path
from urllib import request
from urllib.parse import unquote, urlsplit

import certifi
import evidence_monitor as monitor
import evidence_water as water
import pandas as pd

HERE = Path(__file__).resolve().parent
STORE = HERE / "data/source_evidence/watch"
UTC = dt.UTC
NW = "https://nwdp.nwic.gov.in/api/3/action/package_show?id="
IDP = (
    "https://ckandev.indiadataportal.com/api/3/action/package_show?id=groundwater-level"
)
CATALOGUES = {
    "ap-wells": "andhra-pradesh-gw-sf",
    "cg-manual": "gwl-manual-quarterly-central-ground-water-board-department",
    "cg-telemetry": "ground-water-level-telemetry-daily-cgwb-as-assam",
    "ap-gates": "water-level-and-discharge-scada-hourly-andhra-pradeh",
    "commands": "water-resource-project",
    "aquifers": "aquifer-spread-area",
}
MAX_BYTES = 120_000_000


def now():
    return dt.datetime.now(UTC)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def serial(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def history(root):
    for path in sorted((root / "polls").glob("*.json")):
        yield from json.loads(path.read_bytes())["checks"]


def known(root, cutoff):
    """Last successfully read version at or before an aware timestamp, plus failed check history separately."""
    if cutoff.tzinfo is None:
        raise ValueError("Missing timezone")
    out = {}
    for check in history(root):
        if (
            check["status"] == "failed"
            or dt.datetime.fromisoformat(check["seen_utc"]) > cutoff
        ):
            continue
        if check["key"] not in out or check["seen_utc"] > out[check["key"]]["seen_utc"]:
            out[check["key"]] = check
    return out


def read_object(root, ref):
    if not re.fullmatch("[a-f0-9]{64}", ref):
        raise ValueError("Bad digest")
    data = gzip.decompress((root / "objects" / (ref + ".json.gz")).read_bytes())
    if sha(data) != ref:
        raise ValueError("Changed research observation")
    return json.loads(data)


class SecureHandler(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if (
            urlsplit(newurl).scheme != "https"
            or urlsplit(newurl).netloc != urlsplit(req.full_url).netloc
        ):
            raise ValueError("Review redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, data=None):
    headers = {"User-Agent": "AP-Groundwater-Research/1.0"}
    if data:
        headers.update(
            {
                "Content-Type": "application/json",
                "Origin": "https://apwrims.ap.gov.in",
                "Referer": "https://apwrims.ap.gov.in/mis/reservoir",
            }
        )
    opener = request.build_opener(
        SecureHandler(),
        request.HTTPSHandler(
            context=ssl.create_default_context(cafile=certifi.where())
        ),
    )
    with opener.open(
        request.Request(url, data=data, headers=headers), timeout=65
    ) as res:
        body = res.read(MAX_BYTES + 1)
        if not body or len(body) > MAX_BYTES:
            raise ValueError("Check response length")
        return body, now(), res.headers.get("Last-Modified")


class Poll:
    def __init__(self, root, fetch=download):
        self.start = now()
        self.root = root
        self.fetch = fetch
        self.checks = []
        self.previous = known(root, self.start)
        self.first = {}
        for r in history(root):
            if r["status"] != "failed":
                k = (r["key"], r["sha256"])
                self.first[k] = min(self.first.get(k, r["seen_utc"]), r["seen_utc"])

    def check(self, key, url, parse, data=None):
        arrival = {}
        try:
            body, at, modified = self.fetch(url, data)
            if at.tzinfo is None:
                raise ValueError("Missing time zone")
            at = at.astimezone(UTC)
            arrival = {
                "received_utc": at.isoformat(),
                "received_sha256": sha(body),
                "bytes": len(body),
                "source_modified": modified,
            }
            obj = parse(body, at)
            if not obj:
                raise ValueError("Empty result")
            digest = sha(body)
            old = self.previous.get(key)
            same = bool(old and old["sha256"] == digest)
            content = serial(obj)
            ref = sha(content)
            path = self.root / "objects" / (ref + ".json.gz")
            path.parent.mkdir(exist_ok=True, parents=True)
            if path.exists():
                read_object(self.root, ref)
            else:
                with path.open("xb") as f:
                    f.write(gzip.compress(content, mtime=0))
            rec = {
                "key": key,
                "url": url,
                "seen_utc": at.isoformat(),
                "first_seen_utc": self.first.get((key, digest), at.isoformat()),
                "source_modified": modified,
                "sha256": digest,
                "bytes": len(body),
                "object": ref,
                "status": "same" if same else "changed" if old else "first",
                "previous_success_utc": old["seen_utc"] if old else None,
            }
            if data:
                rec["query"] = json.loads(data)
            self.checks.append(rec)
            return obj
        except Exception as err:  # noqa: BLE001 - isolate each remote parser and retain all other receipts
            self.checks.append(
                dict(
                    key=key,
                    url=url,
                    seen_utc=now().isoformat(),
                    status="failed",
                    error=type(err).__name__,
                    http=getattr(err, "code", None),
                    **arrival,
                )
            )
            print(f"::warning::{key} unavailable ({type(err).__name__})")
            return None

    def save(self):
        folder = self.root / "polls"
        folder.mkdir(exist_ok=True, parents=True)
        name = self.start.strftime("%Y%m%dT%H%M%S%fZ") + ".json"
        path = folder / name
        with path.open("x") as out:
            json.dump(
                {
                    "started_utc": self.start.isoformat(),
                    "research_only": True,
                    "checks": self.checks,
                },
                out,
                indent=2,
            )
            out.write("\n")
        return path


def catalogue(body, key):
    doc = json.loads(body)
    if not doc.get("success"):
        raise ValueError("Catalogue unavailable")
    resources = []
    for r in doc["result"]["resources"]:
        url = r["url"]
        if key in ("cg-manual", "cg-telemetry") and not re.search(
            r"_cgwb_ap_", url, re.IGNORECASE
        ):
            continue
        if key == "idp" and r["id"] not in {
            "f78f7b15-f325-4c39-a291-f44ad4e95334",
            "06d6e79c-61ac-46bb-9e03-c7138911c619",
        }:
            continue
        resources.append(
            {k: r.get(k) for k in ("id", "name", "url", "last_modified", "size")}
        )
    if not resources:
        raise ValueError("No matching resources")
    return sorted(resources, key=lambda x: x["id"])


def records(body, kind):
    if kind == "ap-wells":
        d = pd.read_csv(
            io.BytesIO(body),
            encoding="latin1",
            usecols=["Well ID", "State Name (as per LGD)", "Date", "Well Depth, m"],
        )
        if d.empty or not d["State Name (as per LGD)"].eq("Andhra Pradesh").all():
            raise ValueError("Wrong well network")
        month = pd.to_datetime(d.Date, format="%d-%m-%Y")
        return {
            "rows": len(d),
            "last_date": str(month.max().date()),
            "ids": int(d["Well ID"].nunique()),
            "reported_depth_rows": int(d["Well Depth, m"].notna().sum()),
        }
    if kind == "ap-gates":
        d = pd.read_csv(
            io.BytesIO(body),
            usecols=[
                "State",
                "Station Code",
                "Data Acquisition Time",
                "Data Type",
                "Unit",
                "Data Value",
            ],
        )
        if d.empty or not d.State.eq("Andhra Pradesh").all():
            raise ValueError("Wrong gate archive")
        a = d[d["Data Type"].eq("1AV") & d.Unit.eq("m3/sec")].copy()
        a["date"] = pd.to_datetime(a["Data Acquisition Time"]).dt.strftime("%Y-%m-%d")
        a = a.drop_duplicates().loc[
            lambda x: (
                ~x.duplicated(["Station Code", "Data Acquisition Time"], keep=False)
            )
        ]
        a = a[pd.to_numeric(a["Data Value"], errors="coerce").between(0, 100000)]
        if a.empty:
            raise ValueError("No primary discharge channel")
        by = (
            a.groupby(["Station Code", "date"])["Data Value"]
            .agg(["count", "median"])
            .reset_index()
        )
        return {
            "rows": len(d),
            "last_date": a.date.max(),
            "channel": "1AV",
            "unit": "m3/sec",
            "station_days": json.loads(by.to_json(orient="records")),
        }
    d = pd.read_csv(io.BytesIO(body), encoding="latin1", low_memory=False)
    if (
        not {
            "Station",
            "State",
            "Agency",
            "Data Acquisition Time",
            "Latitude",
            "Longitude",
        }.issubset(d)
        or "Groundwater Level" not in d.columns[-1]
    ):
        raise ValueError("Unexpected CGWB schema")
    if d.empty:
        return {"rows": 0, "held": "header_only"}
    if not (d.State.eq("Andhra Pradesh") & d.Agency.eq("CGWB")).all():
        raise ValueError("Wrong network")
    ts = pd.to_datetime(d["Data Acquisition Time"], format="%d-%m-%Y %H:%M")
    # Retain research points separately from operational telemetry.
    by = (
        d.assign(day=ts.dt.strftime("%Y-%m-%d"))
        .groupby("day")
        .Station.agg(["size", "nunique"])
    )
    return {
        "rows": len(d),
        **{site: monitor.points(d, ts, kind, site) for site in monitor.SITES},
        "last_observation_local": str(ts.max()),
        "day_counts": by.to_dict("index"),
    }


def water_releases(poll):
    day = poll.start.astimezone(water.IST).date()
    poll.check(
        "ap-outlets",
        water.AP,
        lambda b, t: water.ap_outlets(b, day, t),
        water.ap_request(day),
    )
    poll.check("board-outlets", water.TB, lambda b, t: water.tb_outlets(b))
    poll.check("board-drawals", water.TB_YEAR, lambda b, t: water.drawals(b))
    for key, slug in {**CATALOGUES, "idp": None}.items():
        resources = poll.check(
            "catalogue/" + key,
            NW + slug if slug else IDP,
            lambda b, t, key=key: catalogue(b, key),
        )
        if not resources or key not in (
            "ap-wells",
            "cg-manual",
            "cg-telemetry",
            "ap-gates",
        ):
            continue
        for r in resources:
            url = r["url"]
            ranges = re.findall(r"((?:19|20)\d\d)_(20\d\d)", url)
            if not url.lower().endswith(".csv") or (
                ranges and int(ranges[-1][1]) < day.year and key != "ap-wells"
            ):
                continue
            if urlsplit(url).netloc != "nwdp.nwic.gov.in" or not url.startswith(
                "https://"
            ):
                continue
            # Avoid re-downloading large static archives on unchanged days. Recheck on Mondays.
            label = key + "/" + r["id"]
            old = poll.previous.get("catalogue/" + key)
            if (
                key in {"ap-gates", "ap-wells"}
                and day.weekday() != 0
                and label in poll.previous
                and old
                and r in read_object(poll.root, old["object"])
            ):
                continue
            poll.check(label, url, lambda b, t, key=key: records(b, key))


def newest_pdf(links):
    # The central utility lists two known reports in the previous year's directory.
    editions = {}
    for url in links:
        name = unquote(url.split("/")[-1])
        match = re.search(
            r"(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_-]+(?:20)?(\d{2})\b",
            name,
        )
        if match:
            month = list(calendar.month_abbr).index(match[1].title())
            key = (int(match[2]), month)
            if key in [(26, 8), (26, 9)]:
                url = url.replace("/apercfreeagl-25/", "/apercfreeagl-26/")
            editions.setdefault(key, []).append(url)
    return sorted(editions[max(editions)]) if editions else []


def pdf_report(body, at):
    if not body.startswith(b"%PDF-") or b"%%EOF" not in body[-2048:]:
        raise ValueError("Not a complete PDF")
    return {
        "document": "PDF",
        "status": "requires_table_review",
        "file_sha256": sha(body),
    }


def power(poll):
    day = poll.start.astimezone(water.IST).date()
    year = (day.year - int(day.month < 4)) % 100
    indices = [("south-monthly", water.SOUTH, r"/files/.*(?:agl|agric).*\.pdf$")]
    for fy in [year - 1, year]:
        indices.extend(
            [
                (
                    f"south-fy{fy}",
                    f"https://www.apspdcl.in/energy-accounting{fy}-{fy + 1}.php",
                    r"/files/.*Q[1-4].*\.xlsx$",
                ),
                (
                    f"central-fy{fy}",
                    f"https://www.apcpdcl.in/agl-sales-report-FY-{fy}.php",
                    r"apercfreeagl.*\.pdf$",
                ),
            ]
        )
    for key, page, pattern in indices:
        links = poll.check(
            "index/" + key,
            page,
            lambda b, t, page=page, pattern=pattern: water.reports(page, b, pattern),
        )
        if links and (key == "south-monthly" or key == f"central-fy{year}"):
            before = poll.previous.get("index/" + key)
            old_links = read_object(poll.root, before["object"]) if before else links
            additions = set(links) - set(old_links)
            for url in sorted(set(newest_pdf(links)) | additions):
                label = "monthly-pdf/" + sha(url.encode())[:20]
                if (
                    label in poll.previous
                    and day.weekday() != 0
                    and url not in additions
                ):
                    continue
                poll.check(label, url, pdf_report)
        if not links or not key.startswith("south-fy"):
            continue
        for url in links:
            label = "energy/" + sha(url.encode())[:20]
            if (
                label in poll.previous
                and key != f"south-fy{year}"
                and day.weekday() != 0
            ):
                continue
            poll.check(label, url, lambda b, t: quarterly_details(b))


def quarterly_details(body):
    summary, rows = water.feeder_book(body)
    table = (
        pd.DataFrame(rows)
        .groupby(["circle", "division", "subdivision"], as_index=False)
        .agg(feeders=("feeder_code", "size"), received_mu=("received_mu", "sum"))
    )
    summary["circuits"] = monitor.circuits(rows)
    summary["subdivisions"] = json.loads(table.to_json(orient="records"))
    return summary


def assessment():
    # Record the weekly source receipt and its outcome. Never relabel retained data as a fresh observation.
    receipt = HERE.parent / "data/refresh_receipts/field_signals.json"
    source = HERE.parent / "app/data/field_signals.json"
    data = source.read_bytes()
    log = json.loads(receipt.read_bytes())
    if log["outputSha256"] != sha(data):
        raise ValueError("Assessment file and receipt differ")
    obj = json.loads(data)["assessment"]
    return {
        "year": obj["year"],
        "assessment_sha256": sha(serial(obj)),
        "status": log["sections"]["assessment"]["status"],
        "upstream_check": log["checkedAt"],
    }


def availability(root):
    rows = []
    for check in history(root):
        row = {
            k: check.get(k)
            for k in [
                "key",
                "seen_utc",
                "first_seen_utc",
                "previous_success_utc",
                "source_modified",
                "status",
                "sha256",
                "object",
                "url",
            ]
        }
        if check["status"] == "failed":
            row["content_status"] = check["error"]
        else:
            obj = read_object(root, check["object"])
            if isinstance(obj, dict):
                row["observation_through"] = next(
                    (
                        obj[k]
                        for k in (
                            "last_date",
                            "last_observation_local",
                            "quarter_end",
                            "year",
                        )
                        if k in obj
                    ),
                    None,
                )
                row["content_status"] = obj.get("held") or obj.get("status")
            elif obj and isinstance(obj[0], dict):
                row["observation_through"] = obj[0].get("date")
        rows.append(row)
    return pd.DataFrame(rows)


def releases(root):
    """First sighting of a dated observation or listing. Left censored on initial capture."""
    seen = set()
    rows = []
    for c in sorted(history(root), key=lambda r: r["seen_utc"]):
        if c["status"] == "failed":
            continue
        obj = read_object(root, c["object"])
        key = c["key"]
        entries = []
        if key.startswith("index/"):
            entries = [("link_only", url) for url in obj]
        elif key in {"board-outlets", "ap-outlets"}:
            entries = [
                ("outlet", f"{r['date']} | {r['system']} | {r['outlet']}")
                for r in obj
                if r["actual_cusecs"] is not None
            ]
        elif key == "board-drawals":
            entries = [
                (
                    "annual",
                    r["water_year"] + (" partial" if r["partial_through"] else ""),
                )
                for r in obj
            ]
        elif key.startswith("catalogue/"):
            entries = [
                ("catalogue_listing", str(r["id"]) + " | " + str(r["last_modified"]))
                for r in obj
            ]
        elif isinstance(obj, dict):
            if obj.get("held") or obj.get("status") == "retained":
                continue
            if "day_counts" in obj:
                entries = [("observation_day", day) for day in obj["day_counts"]]
            elif "station_days" in obj:
                entries = [
                    ("gauge_day", r["date"] + " | " + r["Station Code"])
                    for r in obj["station_days"]
                ]
            elif obj.get("quarter_end"):
                entries = [("quarter", obj["quarter_end"])]
            elif obj.get("last_date"):
                entries = [("latest_date", obj["last_date"])]
            else:
                entries = [("file", c["sha256"])]
        for kind, item in sorted(entries):
            token = (key, kind, item)
            if token in seen:
                continue
            seen.add(token)
            rows.append(
                {
                    "source": key,
                    "kind": kind,
                    "item": item,
                    "previous_success_utc": c["previous_success_utc"],
                    "first_seen_utc": c["seen_utc"],
                    "first_object": c["object"],
                }
            )
    return pd.DataFrame(rows)


def run(root=STORE):
    poll = Poll(root)
    water_releases(poll)
    power(poll)

    # A retained assessment has a distinct content status inside this local receipt.
    def fetch_receipt(url, data):
        obj = assessment()
        return serial(obj), now(), None

    poll.fetch = fetch_receipt
    poll.check(
        "assessment-receipt",
        "data/refresh_receipts/field_signals.json",
        lambda b, t: json.loads(b),
    )
    path = poll.save()
    focus = monitor.followup(poll.checks, lambda ref: read_object(root, ref))
    focus["poll"] = path.name
    (root / "bollupalli.json").write_text(
        json.dumps(focus, indent=2, allow_nan=False) + "\n"
    )
    print("Bollupalli research", focus["logger"], focus["manual"]["status"])
    releases(root).to_csv(root / "first_seen.csv", index=False)
    availability(root).to_csv(root / "availability.csv", index=False)
    print(
        path.name,
        len(poll.checks),
        "checks",
        sum(c["status"] == "failed" for c in poll.checks),
        "failed",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--store", type=Path, default=STORE)
    options = parser.parse_args()
    if options.online:
        run(options.store)
    else:
        print(len(known(options.store, now())), "known public resources")
