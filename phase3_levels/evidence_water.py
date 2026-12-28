"""Read reported outlets, canal gauges and agricultural feeder accounts for research only."""

import datetime as dt
import io
import json
import math
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TB = "https://tbboard.gov.in/daily_000/daily_level_list.php"
TB_YEAR = "https://tbboard.gov.in/irrigation-wing/details-of-utilisation-of-water-during-the-years-from-1976-77-to-2020-21/"
AP = "https://apwrims.ap.gov.in/api/wateraudit/data/component"
SOUTH = "https://www.apspdcl.in/AGLAssessedSales.php"


class Tables(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.rows, self.links, self.row, self.cell = [], [], [], []
        self.feed(body.decode("utf-8", errors="replace"))

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag == "a" and dict(attrs).get("href"):
            self.links.append(dict(attrs)["href"])

    def handle_data(self, data):
        self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = []
        elif tag == "tr":
            if self.row:
                self.rows.append(self.row)
            self.row = []


def reports(page, body, pattern):
    urls = set()
    for link in Tables(body).links:
        url = urljoin(page, quote(link.strip(), safe="/:%-_."))
        loc = urlsplit(url)
        if (
            loc.scheme == "https"
            and loc.netloc == urlsplit(page).netloc
            and re.search(pattern, loc.path, re.IGNORECASE)
        ):
            urls.add(url)
    if not urls:
        raise ValueError("No recognized utility reports")
    return sorted(urls)


def number(raw):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        v = float(str(raw).replace(",", "").strip())
        return v if math.isfinite(v) and v >= 0 else None
    except ValueError:
        return None


def tb_outlets(body, day=None):
    rows = Tables(body).rows
    found = re.search(
        r"as on:\s*(\d\d-\d\d-\d{4})", body.decode(errors="replace"), re.IGNORECASE
    )
    if not found:
        raise ValueError("Missing board date")
    date = dt.datetime.strptime(found[1], "%d-%m-%Y").date()
    if day and day != date:
        raise ValueError("Board returned a different day")
    i = rows.index(["Indent", "Actual", "Indent", "Actual"])
    if rows[i - 1] != ["RBHLC - in Cusecs", "RBLLC - in Cusecs"]:
        raise ValueError("Check canal columns and units")
    data = []
    for j in range(i + 1, i + 17, 2):
        names, values = rows[j : j + 2]
        if len(names) != 2 or len(values) != 4 or not all("Km" in k for k in names):
            raise ValueError("Check distributaries")
        for k, system in enumerate(["RBHLC", "RBLLC"]):
            data.append(
                {
                    "date": str(date),
                    "system": system,
                    "outlet": names[k],
                    "requested_cusecs": number(values[k * 2]),
                    "actual_cusecs": number(values[k * 2 + 1]),
                }
            )
    if len({v["outlet"] for v in data}) != 16 or not any(
        v["actual_cusecs"] is not None for v in data
    ):
        raise ValueError("Missing or duplicate gauges")
    return data


def drawals(body):
    rows = Tables(body).rows
    if not any(
        r[3:7] == ["Karnataka", "Andhra Pradesh", "Telangana", "Total"] for r in rows
    ):
        raise ValueError("Board irrigation header changed")
    txt = " ".join(" ".join(r) for r in rows)
    if "Tmcft" not in txt or "Drawals for Irrigation" not in txt:
        raise ValueError("Unknown units")
    out = []
    for r in rows:
        if (
            len(r) < 10
            or not re.fullmatch(r"20\d\d-\d\d", r[0])
            or int(r[0][:4]) < 2014
        ):
            continue
        inputs = [number(v) for v in r[3:7]]
        if None in inputs:
            continue
        if abs(sum(inputs[:3]) - inputs[3]) > 0.003:
            continue
        partial = re.search(rf"{r[0]}\s+upto\s+([\d.]+)", txt, re.IGNORECASE)
        out.append(
            {
                "water_year": r[0],
                "andhra_pradesh_tmc": inputs[1],
                "partial_through": partial[1] if partial else None,
            }
        )
    if len(out) < 5:
        raise ValueError("Incomplete drawal table")
    return out


# Keep selected named outlet readings. No assumption about command areas or farm deliveries.
SYSTEMS = {
    "GANDIKOTA RESERVOIR": ["Gandikota CBR", "GKLI", "GNSS Main Canal"],
    "BRAHMAMSAGAR RESERVOIR": ["Left Canal", "Right Canal"],
    "VELOGODU BALANCING RESERVOIR": ["Main Canal", "1R Sluice", "1L Sluice"],
    "MYLAVARAM(PENNAR) RESERVOIR": ["South Canal", "North Canal"],
    "PENNA AHOBILAM BALANCING RESERVOIR": ["Right Canal"],
    "MID PENNAR RESERVOIR": ["North Canal", "South Canal"],
    "OWK RESERVOIR": ["SRBC", "GNSS"],
    "BHAIRAVANITHIPPA PROJECT": ["LMC", "RMC"],
    "UPPER PENNAR": ["LMC", "RMC"],
    "SUNKESULA BARRAGE": ["KC CANAL"],
    "PINCHA PROJECT": ["Left Canal", "Right Canal"],
    "PENNAR KUMUDWATHI PROJECT (ANICUT)": ["Left main Canal", "RMC"],
}


def ap_request(day):
    stamp = day.strftime("%Y%m%d")
    return json.dumps(
        {
            "data": {
                "page": "waterbalance",
                "component": "RESERVOIR",
                "period": "MONSOON",
                "view": "Admin",
                "locations": [],
                "locType": "State",
                "startDate": stamp,
                "endDate": stamp,
            }
        }
    ).encode()


def ap_outlets(body, day, at):
    raw = json.loads(body)
    result = []
    seen = set()
    for item in raw["major"] + raw["medium"]:
        system = item["locationName"]
        if system not in SYSTEMS:
            continue
        if system in seen:
            raise ValueError("Duplicate reservoir")
        seen.add(system)
        point = (item.get("reservoirDataMap") or {}).get("current") or {}
        ts = number(point.get("eventGenTs"))
        obs = dt.datetime.fromtimestamp(ts / 1000, IST) if ts else None
        splits = point.get("splitsDataMap") or {}
        for name in SYSTEMS[system]:
            values = {
                number(splits[k]) for k in [name, system + "-" + name] if k in splits
            }
            flow = next(iter(values)) if len(values) == 1 else None
            valid = obs and obs.date() == day and obs <= at
            result.append(
                {
                    "date": str(day),
                    "system": system,
                    "outlet": name,
                    "observed_ist": obs.isoformat() if obs else None,
                    "actual_cusecs": flow if valid else None,
                    "status": "date_held"
                    if not valid
                    else "missing"
                    if flow is None
                    else "reported",
                }
            )
    if not seen:
        raise ValueError("No known outlets")
    return sorted(result, key=lambda x: (x["system"], x["outlet"]))


def quarter(raw):
    dates = re.findall(
        r"(January|April|July|October|March|June|September|December)[\s,'.…]*(20\d\d)",
        str(raw),
        re.IGNORECASE,
    )
    if len(dates) != 2:
        raise ValueError(f"Quarter missing from workbook {raw}")
    (a, year), (b, last) = dates
    periods = {
        "january": ("march", "03"),
        "april": ("june", "06"),
        "july": ("september", "09"),
        "october": ("december", "12"),
    }
    end, mm = periods[a.lower()]
    if year != last or b.lower() != end:
        raise ValueError("Unexpected period")
    return f"{year}-{mm}"


def feeder_book(payload):
    """Quarter is read from the workbook. Aggregate only rural agricultural feeder inputs."""
    import openpyxl

    book = openpyxl.load_workbook(
        io.BytesIO(payload), data_only=True, read_only=True, keep_links=False
    )
    try:
        (tab,) = [s for s in book if "feeder" in s.title.lower()]
        (annex,) = [s for s in book if "annex" in s.title.lower()]
        headers = list(tab.iter_rows(values_only=True, max_row=3, max_col=14))
        end = quarter(headers[1][0])
        if not (
            "feeder code" in str(headers[2][6]).lower()
            and "received at feeder" in str(headers[2][10]).lower()
            and "mu" in str(headers[2][10]).lower()
        ):
            raise ValueError("Unknown electricity units")
        cells = list(annex.iter_rows(values_only=True, max_row=11, max_col=6))
        if (
            "un-metered" not in str(cells[3][4]).lower()
            or "metered" not in str(cells[3][3]).lower()
        ):
            raise ValueError("Missing billed energy split")
        (ag,) = [r for r in cells if str(r[2]).strip().lower() == "agricultural"]
        met, unmet, total = map(number, ag[3:6])
        if (
            None in (met, unmet, total)
            or total <= 0
            or abs(met + unmet - total) > 0.001
        ):
            raise ValueError("Agricultural energy mismatch")
        raw = [
            r
            for r in tab.iter_rows(
                values_only=True, min_row=4, max_row=25000, max_col=12
            )
            if str(r[0]).strip().isdigit()
        ]
        if len(raw) < 1000 or max(int(r[0]) for r in raw) >= 24995:
            raise ValueError("Check feeder coverage")
        counts = Counter(str(r[6]).strip() for r in raw)
        rows = []
        held = 0
        for r in raw:
            if not str(r[8]).strip().lower().startswith("rural-agl"):
                continue
            key = str(r[6]).strip()
            value = number(r[10])
            if (
                not key.isdigit()
                or counts[key] != 1
                or value is None
                or not all(r[2:5])
            ):
                held += 1
                continue
            rows.append(
                {
                    "quarter_end": end,
                    "circle": str(r[2]).strip(),
                    "division": str(r[3]).strip(),
                    "subdivision": str(r[4]).strip(),
                    "feeder_code": key,
                    "station_name": str(r[5] or "").strip(),
                    "feeder_name": str(r[7] or "").strip(),
                    "serial": int(r[0]),
                    "kind": str(r[8]).strip(),
                    "received_mu": value,
                }
            )
        if len(rows) < 1000:
            raise ValueError("Missing rural agriculture feeders")
        info = {
            "quarter_end": end,
            "metered_ag_mu": met,
            "unmetered_ag_mu": unmet,
            "billed_ag_mu": total,
            "metered_share": met / total,
            "feeders": len(rows),
            "excluded_rows": held,
        }
        return info, rows
    finally:
        book.close()
