"""Synthetic aggregates only, confined to pytest's temporary directory."""
import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase3_levels"))
import import_agriculture_inputs as intake  # noqa: E402

CROP, CANAL = "crop_booking", "canal_delivery"
UID = "11111111-2222-4333-8444-555555555555"
PAIR = {"uuid": UID, "lgdCode": "1234"}
BASE = {"sourceSeriesId": UID, "mandalLgdCode": "1234", "fieldCount": "15"}
ROWS = {
    CROP: dict(BASE, cropCode="maize", season="kharif", seasonYear="2024", bookedAreaHa="22.25",
               sowingStart="", sowingEnd="", observedStage="", stageObservedOn=""),
    CANAL: dict(BASE, canalId="C1", commandAreaId="A1", deliveredVolumeM3="0"),
}


@pytest.fixture
def source(tmp_path):
    context = tmp_path / "context.json"
    context.write_text(json.dumps({"rainfall": {"mandals": [PAIR]}}))
    return tmp_path, tmp_path / "output", context


def drop(paths, kind, rows=None, **overrides):
    folder, _, _ = paths
    rows = [ROWS[kind]] if rows is None else rows
    columns = list(rows[0]) if rows else list(ROWS[kind])
    path = folder / f"{kind}.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    meta = {**intake.FEEDS[kind], "exportId": "TEST1", "crosswalkId": "TESTMAP",
            "periodStart": "2024-06-01", "periodEnd": "2024-06-30", "availableAt": "2024-06-30T18:30:00Z",
            "rowCount": len(rows), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "sourceFields": {k: k for k in intake.COLUMNS[kind]}}
    meta.update(overrides)
    (folder / f"{kind}.json").write_text(json.dumps(meta))
    return meta


@pytest.mark.parametrize("kind", [CROP, CANAL])
def test_aggregate_roundtrip_with_provenance_and_idempotence(source, kind):
    meta = drop(source, kind)
    assert intake.refresh(kind, *source) == "imported"
    path = source[1] / f"{kind}.json"
    before = path.read_bytes()
    data = json.loads(before)
    assert data["provenance"] == meta
    assert data["kind"] == kind and data["contractVersion"] == "1.0.0"
    assert intake.timestamp(data["importedAt"]) >= intake.timestamp(meta["availableAt"])
    row, = data["rows"]
    assert row["sourceSeriesId"] == UID and row["fieldCount"] == 15
    if kind == CROP:
        assert row["bookedAreaHa"] == 22.25
        assert row["sowingStart"] is row["observedStage"] is None
    else:
        assert row["deliveredVolumeM3"] == 0
    assert intake.refresh(kind, *source) == "unchanged"
    assert path.read_bytes() == before


@pytest.mark.parametrize("kind,changes", [
    (CROP, {"unit": "acres"}), (CROP, {"source": "press"}), (CROP, {"grain": "farmer"}),
    (CROP, {"exportId": ""}), (CROP, {"sourceFields": {}}), (CROP, {"rowCount": True}),
    (CROP, {"rowCount": 2}), (CROP, {"sha256": "0" * 64}), (CROP, {"periodStart": "2024-07-01"}),
    (CROP, {"availableAt": "2024-06-30T18:29:59Z"}), (CROP, {"availableAt": "2024-07-01T00:00:00"}),
    (CROP, {"availableAt": "2999-01-01T01:00:00Z"}), (CANAL, {"unit": "cusecs"}),
    (CANAL, {"crosswalkId": ""}), (CANAL, {"grain": "project"}),
    (CANAL, {"measure": "headworks_release"}), (CANAL, {"measure": "scheduled_allocation"}),
    (CANAL, {"sourceFields": dict({k: k for k in intake.COLUMNS[CANAL]}, deliveredVolumeM3="release_m3")}),
    (CANAL, {"extra": "rejected"}),
])
def test_bad_manifest_preserves_snapshot(source, kind, changes):
    drop(source, kind)
    intake.refresh(kind, *source)
    path = source[1] / f"{kind}.json"
    before = path.read_bytes()
    drop(source, kind, **changes)
    with pytest.raises(ValueError):
        intake.refresh(kind, *source)
    assert path.read_bytes() == before


@pytest.mark.parametrize("kind,changes", [
    (CROP, {"farmerId": "forbidden"}), (CROP, {"sourceSeriesId": "not-known"}),
    (CROP, {"mandalLgdCode": "1235"}), (CROP, {"bookedAreaHa": "NaN"}),
    (CROP, {"bookedAreaHa": "0"}), (CROP, {"cropCode": ""}), (CROP, {"seasonYear": "2028"}),
    (CROP, {"sowingStart": "2024-06-04"}), (CROP, {"observedStage": "flowering"}),
    (CROP, {"observedStage": "early", "stageObservedOn": "2024-07-10"}),
    (CANAL, {"fieldCount": "1"}), (CANAL, {"deliveredVolumeM3": "-1"}),
    (CANAL, {"deliveredVolumeM3": "Inf"}), (CANAL, {"deliveredVolumeM3": ""}),
    (CANAL, {"commandAreaId": ""}), (CANAL, {"canalId": "total"}), (CANAL, {"surveyNo": "forbidden"}),
])
def test_rejects_unusable_rows(source, kind, changes):
    drop(source, kind, [dict(ROWS[kind], **changes)])
    with pytest.raises(ValueError):
        intake.refresh(kind, *source)
    assert not source[1].exists()


def test_observed_stage_needs_source_fields(source):
    row = dict(ROWS[CROP], observedStage="initial", stageObservedOn="2024-06-25",
               sowingStart="2024-06-08", sowingEnd="2024-06-10")
    fields = {k: k for k in row}
    drop(source, CROP, [row], sourceFields=dict(fields, observedStage=None))
    with pytest.raises(ValueError, match="without source field"):
        intake.refresh(CROP, *source)
    drop(source, CROP, [row])
    assert intake.refresh(CROP, *source) == "imported"


def test_empty_duplicate_and_ambiguous_source(source):
    for rows in ([], [ROWS[CANAL]] * 2):
        drop(source, CANAL, rows)
        with pytest.raises(ValueError):
            intake.refresh(CANAL, *source)
    drop(source, CANAL)
    for other in (dict(PAIR, uuid="different"), dict(PAIR, lgdCode="9999")):
        source[2].write_text(json.dumps({"rainfall": {"mandals": [PAIR, other]}}))
        with pytest.raises(ValueError, match="ambiguous"):
            intake.refresh(CANAL, *source)


def test_replay_and_truncated_revision_guards(source):
    rows = [ROWS[CANAL], dict(ROWS[CANAL], commandAreaId="A2")]
    drop(source, CANAL, rows)
    intake.refresh(CANAL, *source)
    path = source[1] / "canal_delivery.json"
    before = path.read_bytes()
    later = {"availableAt": "2024-08-01T01:00:00+05:30"}
    for changes in (dict(exportId="TEST2", periodEnd="2024-06-29"), dict(exportId="TEST2"),
                    dict(**later, exportId="TEST2", periodEnd="2024-07-30"),
                    dict(**later, exportId="TEST1"), dict(**later, exportId="TEST2")):
        drop(source, CANAL, **changes)
        with pytest.raises(ValueError):
            intake.refresh(CANAL, *source)
        assert path.read_bytes() == before
    drop(source, CANAL, rows, **later, exportId="TEST2")
    assert intake.refresh(CANAL, *source) == "imported"
    drop(source, CANAL, rows, exportId="TEST3", periodStart="2024-07-01", periodEnd="2024-07-31",
         availableAt="2024-08-02T00:00:00Z")
    assert intake.refresh(CANAL, *source) == "imported"


def test_atomic_failure_preserves_bytes(source, monkeypatch):
    drop(source, CROP)
    intake.refresh(CROP, *source)
    target = source[1] / "crop_booking.json"
    before = target.read_bytes()
    drop(source, CROP, exportId="T2", availableAt="2024-07-05T00:00:00Z")

    def interrupted(*_):
        raise OSError("interrupted")

    monkeypatch.setattr(intake.os, "replace", interrupted)
    with pytest.raises(OSError):
        intake.refresh(CROP, *source)
    assert target.read_bytes() == before and list(source[1].iterdir()) == [target]


def test_configured_feeds_run_independently_and_errors_are_redacted(source, monkeypatch, capsys):
    root, output, context = source
    real_refresh = intake.refresh
    monkeypatch.setattr(intake, "refresh", lambda kind, directory: real_refresh(kind, directory, output, context))
    for key in ("AP_CROP_BOOKING_DIR", "AP_CANAL_DELIVERY_DIR"):
        monkeypatch.delenv(key, raising=False)
    assert intake.main([]) == 0 and not output.exists()
    drop(source, CROP, [dict(ROWS[CROP], farmerName="never-log-this")])
    drop(source, CANAL)
    monkeypatch.setenv("AP_CROP_BOOKING_DIR", str(root))
    assert intake.main(["--canal-delivery-dir", str(root)]) == 1
    assert (output / "canal_delivery.json").exists() and not (output / "crop_booking.json").exists()
    err = capsys.readouterr().err
    assert "rejected" in err and "never-log-this" not in err and str(root) not in err


def test_blank_templates_are_schema_only():
    for kind, spec in intake.FEEDS.items():
        folder = ROOT / "docs/agriculture_inputs"
        assert (folder / f"{kind}.csv").read_text().splitlines() == [",".join(intake.COLUMNS[kind])]
        meta = json.loads((folder / f"{kind}.json").read_text())
        assert set(meta) == set(spec) | intake.META and all(meta[k] == v for k, v in spec.items())
        assert set(meta["sourceFields"]) == set(intake.COLUMNS[kind])
        assert meta["rowCount"] is None and not meta["exportId"]


def test_no_proxy_stage_even_with_an_observation_date(source):
    drop(source, CROP, [dict(ROWS[CROP], observedStage="estimated_mid", stageObservedOn="2024-06-30")])
    with pytest.raises(ValueError, match="observed"):
        intake.refresh(CROP, *source)


def test_missing_control_or_corrupt_previous_snapshot_is_not_silently_replaced(source):
    drop(source, CROP)
    intake.refresh(CROP, *source)
    target = source[1] / "crop_booking.json"
    target.write_bytes(b"{")
    with pytest.raises(ValueError):
        intake.refresh(CROP, *source)
    (source[0] / "crop_booking.json").unlink()
    with pytest.raises(FileNotFoundError):
        intake.refresh(CROP, *source)
    assert target.read_bytes() == b"{"


def test_approved_identity_is_not_a_name_or_index(source):
    source[2].write_text(json.dumps({"rainfall": {"mandals": [dict(PAIR, uuid="name-only")]}}))
    drop(source, CROP, [dict(ROWS[CROP], sourceSeriesId="name-only")])
    with pytest.raises(ValueError, match="mandal"):
        intake.refresh(CROP, *source)


def test_private_features_respect_actual_import_time_and_keep_zero_distinct_from_absence(source):
    from datetime import timedelta
    from agriculture_trial_inputs import preserve, as_of
    _, out, _ = source
    for kind in (CANAL, CROP):
        drop(source, kind)
        intake.refresh(kind, *source)
        snapshot = json.loads((out / (kind + ".json")).read_bytes())
        preserve(snapshot, out)
        preserve(snapshot, out)
        cutoff = intake.timestamp(snapshot["importedAt"])
        assert as_of(kind, "2024-06", cutoff - timedelta(seconds=1), out) == {}
        assert as_of(kind, "2024-05", cutoff, out) == {}
        result = as_of(kind, "2024-06", cutoff, out)
        assert set(result) == {UID}
        if kind == CANAL:
            assert result[UID] == {"deliveredVolumeM3": 0}
        else:
            assert result[UID] == {("kharif", "2024", "maize"): 22.25}
