"""Offline INGRES contract and receipt checks. Only temporary files can be published here."""
import datetime
import hashlib
import io
import json
import socket
import sys
import urllib.error
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3_levels"))
import fetch_field_signals as ffs  # noqa: E402

TODAY = datetime.date(2026, 12, 28)
YEAR = "2025-2026"
PRIOR = "2024-2025"


def row(name, year, count=1):
    """Synthetic, additive fixture in hectare-metres. The official state share is independent."""
    def amount(value):
        return {"total": value * count}

    return {
        "locationName": name, "locationUUID": None if name == "Total" else name, "year": year,
        "stageOfExtraction": {"total": 32.4 if year == YEAR else 31.5},
        "currentAvailabilityForAllPurposes": amount(10), "category": {"total": "safe"},
        "draftData": {"total": amount(3), "agriculture": amount(2), "domestic": amount(1), "industry": amount(0)},
        "availabilityForFutureUse": amount(7), "rainfall": {"total": 900},
    }


def public_rows(body):
    year = body["year"]
    if year not in (YEAR, PRIOR):
        return []
    if body["loctype"] == "STATE":
        assert body["locuuid"] == ffs.AP_UUID
        return [row(f"D{i}", year, 33) for i in range(20)] + [row("Total", year, 660)]
    return [row(f"{body['locname']}-{i}", year) for i in range(33)]


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(ffs.time, "sleep", lambda _: None)


def test_two_complete_years_and_salinity(monkeypatch):
    def post(body):
        rows = public_rows(body)
        if body["loctype"] == "DISTRICT":
            rows[0].update(category={"total": "salinity"}, stageOfExtraction={"total": -100000})
        return rows

    monkeypatch.setattr(ffs, "geometry", lambda: [None] * 660)
    monkeypatch.setattr(ffs, "match_units", lambda units, _: ({i: [{**u, "match": "exact"}]
                                                              for i, u in enumerate(units)}, []))
    report = ffs.build_assessment(TODAY, post)
    assert (report["year"], report["previousYear"]) == (YEAR, PRIOR)
    assert report["state"]["units"] == 660 and report["state"]["categories"]["salinity"] == 20
    assert report["mandals"][0]["stage"] is None
    assert report["state"]["stagePct"] == 32.4
    assert report["state"]["previousStagePct"] == 31.5


@pytest.mark.parametrize("bad", [
    {"error": "failed"}, None, [{"locationName": "Total"}], [row("district", YEAR)],
    [row("district", PRIOR)], [row("district", YEAR)] * 2,
])
def test_partial_or_wrong_state_is_never_an_unpublished_year(bad):
    with pytest.raises(RuntimeError, match="INGRES"):
        ffs.assessment_year(YEAR, lambda _: bad)


@pytest.mark.parametrize("fault", ["empty", "short", "duplicate", "category", "stage", "volume", "wrong-year"])
def test_a_bad_district_invalidates_the_whole_year_even_above_600_units(fault):
    def post(body):
        rows = public_rows(body)
        if body["locname"] == "D19":
            if fault == "empty":
                return []
            if fault == "short":
                return rows[:-1]
            if fault == "duplicate":
                rows[0]["locationUUID"] = "D0-0"
            if fault == "category":
                rows[0]["category"] = {"total": "unknown"}
            if fault == "stage":
                rows[0]["stageOfExtraction"] = {"total": float("nan")}
            if fault == "volume":
                rows[0]["draftData"]["total"]["total"] = True
            if fault == "wrong-year":
                rows[0]["year"] = PRIOR
        return rows

    with pytest.raises(RuntimeError, match="INGRES"):
        ffs.assessment_year(YEAR, post)


def test_missing_comparison_or_replayed_year_fails_closed():
    with pytest.raises(RuntimeError, match="consecutive"):
        ffs.build_assessment(TODAY, lambda body: public_rows(body) if body["year"] == YEAR else [])

    def replay(body):
        rows = public_rows({**body, "year": YEAR})
        for item in rows:
            del item["year"]
        return rows

    with pytest.raises(RuntimeError, match="identical"):
        ffs.build_assessment(TODAY, replay)


@pytest.mark.parametrize(("mime", "answer"), [("text/html", b"[]"), ("application/json", b'{"error":1}')])
def test_transport_rejects_error_envelopes_and_html(monkeypatch, mime, answer):
    def respond(request, timeout):
        assert request.full_url == ffs.INGRES and request.get_method() == "POST"
        assert json.loads(request.data)["year"] == YEAR
        response = io.BytesIO(answer)
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = mime
        return response

    monkeypatch.setattr(ffs.urllib.request, "build_opener", lambda *args: SimpleNamespace(open=respond))
    with pytest.raises(RuntimeError, match="INGRES expected"):
        ffs.ingres_post(ffs.ingres_body("ANDHRA PRADESH", "STATE", ffs.AP_UUID, YEAR))


def test_no_redirect_or_unverified_tls(monkeypatch):
    with pytest.raises(RuntimeError, match="redirect"):
        ffs._IngresNoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid")
    monkeypatch.setattr(ffs, "_tls_context", lambda: SimpleNamespace(verify_mode=0, check_hostname=False))
    with pytest.raises(RuntimeError, match="verified HTTPS"):
        ffs.ingres_post({})


def test_probe_never_writes_or_retries_missing_host(monkeypatch, capsys):
    calls = []

    def missing(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "no host"))

    monkeypatch.setattr(ffs.urllib.request, "build_opener", lambda *args: SimpleNamespace(open=missing))
    monkeypatch.setattr(ffs, "write_text", lambda *_: pytest.fail("probe wrote an output"))
    monkeypatch.setattr(sys, "argv", ["fetch_field_signals.py", "--probe-ingres"])
    assert ffs.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert calls == [ffs.INGRES] and "DNS" in result["error"]
    assert result["status"] == "retained" and not result["fresh"]
    assert result["year"] == ffs.load_json(ffs.OUT)["assessment"]["year"]


def test_vintage_is_distinct_from_freshness(monkeypatch):
    stored = {"year": YEAR, "previousYear": PRIOR, "state": {"units": 688, "matched": 664}, "districts": [1]}
    monkeypatch.setattr(ffs, "build_assessment", lambda day: stored.copy())
    latest, receipt = ffs.refresh_assessment(TODAY, stored)
    assert receipt["fresh"] and not receipt["vintageChanged"] and receipt["fetchedAt"]
    assert "fetchedAt" not in stored
    monkeypatch.setattr(ffs, "build_assessment", lambda day: {**stored, "year": "2026-2027", "previousYear": YEAR})
    _, receipt = ffs.refresh_assessment(TODAY, latest)
    assert receipt["fresh"] and receipt["vintageChanged"]
    for bad in ({"year": PRIOR}, {**stored, "state": {"units": 687}},
                {**stored, "state": {"units": 688, "matched": 660}}, {**stored, "districts": []}):
        monkeypatch.setattr(ffs, "build_assessment", lambda day: bad)
        kept, receipt = ffs.refresh_assessment(TODAY, latest)
        assert kept is latest and receipt["status"] == "retained" and not receipt["fresh"]
        assert receipt["fetchedAt"] == latest["fetchedAt"] and receipt["year"] == YEAR


def test_skip_and_no_prior_data(monkeypatch):
    def offline(day):
        raise TimeoutError("offline")

    monkeypatch.setattr(ffs, "build_assessment", offline)
    data, receipt = ffs.refresh_assessment(TODAY, None)
    assert data is None and receipt["status"] == "unavailable" and receipt["year"] is None
    _, receipt = ffs.refresh_assessment(TODAY, {"year": YEAR}, skip=True)
    assert receipt["status"] == "kept" and not receipt["fresh"] and "checkedAt" not in receipt


def test_time_budget_stops_further_requests(monkeypatch):
    monkeypatch.setattr(ffs, "INGRES_BUDGET_S", 0)
    with pytest.raises(RuntimeError, match="budget"):
        ffs.build_assessment(TODAY, lambda body: pytest.fail("no time left to send a request"))


def test_partial_receipt_matches_preserved_assessment_and_map(tmp_path, monkeypatch):
    original = Path(ffs.OUT).read_bytes()
    previous = json.loads(original)["assessment"]
    for name in ("OUT", "MANDALS_OUT", "RECEIPT"):
        monkeypatch.setattr(ffs, name, str(tmp_path / f"{name}.json"))
    Path(ffs.OUT).write_bytes(original)
    monkeypatch.setattr(ffs, "build_assessment", lambda _: {"year": "2000-2001"})
    monkeypatch.setattr(sys, "argv", ["fetch_field_signals.py", "--only=assessment"])
    assert ffs.main() == 0  # the weekly job tolerates a partial refresh
    receipt = ffs.load_json(ffs.RECEIPT)
    output = ffs.load_json(ffs.OUT)
    assert receipt["status"] == "partial" and receipt["sections"]["assessment"]["status"] == "retained"
    assert receipt["checkedAt"] == output["generatedAt"]
    assert receipt["outputSha256"] == hashlib.sha256(Path(ffs.OUT).read_bytes()).hexdigest()
    assert output["assessment"] == previous
    assert receipt["assessmentYear"] == ffs.load_json(ffs.MANDALS_OUT)["assessment"]["year"] == previous["year"]
