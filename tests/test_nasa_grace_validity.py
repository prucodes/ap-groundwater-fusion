"""Offline checks for the GRACE-DA date and all-or-nothing refresh."""
import csv
import json
import shutil
import sys
from pathlib import Path

import netCDF4
import numpy as np
import pytest
import rasterio

from phase3_levels import refresh_nasa_grace as refresh
from scripts import download_nasa_grace_da as nasa


@pytest.fixture
def product(tmp_path, monkeypatch):
    source = tmp_path / "product"
    source.mkdir()
    with netCDF4.Dataset(source / "time.nc4", "w") as nc:
        for key, size in (("time", 1), ("lat", 600), ("lon", 1440)):
            nc.createDimension(key, size)
        time = nc.createVariable("time", "f8", ("time",))
        time.units = " days since 2020-01-01 00:00:00"
        time.begin_date = "20200107"
        time[:] = [6]
        nc.createVariable("lat", "f4", ("lat",))[:] = np.arange(-59.875, 90, .25)
        nc.createVariable("lon", "f4", ("lon",))[:] = np.arange(-179.875, 180, .25)
        for i, name in enumerate(nasa.DEFAULT_URLS):
            variable = nc.createVariable(name.split("_")[0] + "_inst", "f4",
                                         ("time", "lat", "lon"), fill_value=-999)
            variable.units = "%"
            variable.cell_methods = "time: point"
            grid = np.full((600, 1440), 15 + i, dtype="float32")
            grid[0, 0] = -999
            variable[0] = grid[::-1]
            with rasterio.open(source / name, "w", driver="GTiff", count=1, height=600, width=1440,
                               crs="EPSG:4326", dtype="float32", nodata=-999,
                               transform=rasterio.transform.from_origin(-180, 90, .25, .25)) as ds:
                ds.write(grid, 1)

    def local_copy(url, output, context=None):
        assert url in [*nasa.DEFAULT_URLS.values(), nasa.NETCDF_URL]
        assert context is None
        shutil.copyfile(source / ("time.nc4" if url == nasa.NETCDF_URL else Path(url).name), output)

    monkeypatch.setattr(nasa, "stream_download", local_copy)
    return source


def cli(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["download", "--overwrite", "--output-dir", str(tmp_path),
                                      "--manifest", str(tmp_path / "manifest.csv"),
                                      "--source-manifest", str(tmp_path / "sources.csv")])
    return nasa.main()


def test_verified_date_distinct_from_fetch_and_bound_to_all_three_hashes(product, tmp_path, monkeypatch):
    assert cli(tmp_path, monkeypatch) == 0
    receipt = tmp_path / "nasa_grace.json"
    with (tmp_path / "manifest.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert all(r["valid_period"] == "2020-01-07" and r["time_source_url"] == nasa.NETCDF_URL
               and r["fetch_date"] != r["valid_period"] for r in rows)
    prov = {"fetch_date": "2020-01-13", "rasters": [
        {"raster_name": Path(r["local_path"]).name, "sha256_short": r["sha256"][:12],
         "fetch_date": "2020-01-13"} for r in rows
    ]}
    assert refresh.grace_valid_period(prov, receipt) == "2020-01-07"
    prov["rasters"][0]["sha256_short"] = "0" * 12
    assert refresh.grace_valid_period(prov, receipt) is None
    prov["rasters"][0]["sha256_short"] = rows[0]["sha256"][:12]
    other = json.loads(receipt.read_text())["releases"][0]
    other["valid_period"] = "2020-01-08"
    with pytest.raises(ValueError, match="Ambiguous"):
        nasa.receipt_bytes(receipt, other)
    receipt.write_text(json.dumps({"releases": [*json.loads(receipt.read_text())["releases"], other]}))
    assert refresh.grace_valid_period(prov, receipt) is None
    receipt.write_text("invalid")
    assert refresh.grace_valid_period(prov, receipt) is None


@pytest.mark.parametrize("failure", ["mixed", "time", "missing", "html"])
def test_reject_partial_or_mixed_release_without_changing_files(product, tmp_path, monkeypatch, failure):
    assert cli(tmp_path, monkeypatch) == 0
    previous = {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    if failure == "mixed":
        with netCDF4.Dataset(product / "time.nc4", "a") as nc:
            nc["sfsm_inst"][0, 22, 19] = 42
    elif failure == "time":
        with netCDF4.Dataset(product / "time.nc4", "a") as nc:
            nc["time"].begin_date = "20200106"
    elif failure == "missing":
        (product / "time.nc4").unlink()
    else:
        (product / "sfsm_perc_025deg_GL.tif").write_text("<html>Error</html>")
    with pytest.raises((ValueError, OSError)):
        cli(tmp_path, monkeypatch)
    assert all(path.read_bytes() == data for path, data in previous.items())


def test_rollback_on_second_replace(tmp_path, monkeypatch):
    first, second = tmp_path / "one", tmp_path / "two"
    first.write_bytes(b"previous")
    replace = Path.replace

    def fail_second(self, destination):
        if destination == second:
            raise OSError("write failed")
        return replace(self, destination)

    monkeypatch.setattr(Path, "replace", fail_second)
    with pytest.raises(OSError):
        nasa.publish_files({first: b"changed", second: b"new"})
    assert first.read_bytes() == b"previous"
    assert not second.exists()


def test_check_only_and_district_protection(product, tmp_path, monkeypatch):
    samples = tmp_path / "satellite_station_samples.json"
    prov = tmp_path / "nasa_provenance.json"
    receipt = tmp_path / "nasa_grace.json"
    samples.write_text(json.dumps([{"longitude": "80", "latitude": "15", "district_name": "X"}]))
    prov.write_text(json.dumps({"rasters": [{"raster_name": k} for k in nasa.DEFAULT_URLS]}))
    geometry = tmp_path / "ap_district_geometry.json"
    geometry.write_text('{"districts": [{"d": "X", "gw_percentile": 0}]}')
    old = (samples.read_bytes(), prov.read_bytes())
    refresh.refresh(tmp_path, receipt, check_only=True)
    assert not receipt.exists()
    with pytest.raises(ValueError, match="District values differ"):
        refresh.refresh(tmp_path, receipt)
    assert (samples.read_bytes(), prov.read_bytes()) == old
    geometry.write_text('{"districts": [{"d": "X", "gw_percentile": 15, "rootzone_percentile": 16, "surface_percentile": 17}]}')
    refresh.refresh(tmp_path, receipt)
    assert refresh.grace_valid_period(json.loads(prov.read_text()), receipt) == "2020-01-07"
    assert json.loads(samples.read_text())[0]["groundwater_percentile"] == "15.0"


def test_complete_cache_untouched_partial_cache_rejected(product, tmp_path, monkeypatch):
    assert cli(tmp_path, monkeypatch) == 0
    old = {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    monkeypatch.setattr(sys, "argv", [arg for arg in sys.argv if arg != "--overwrite"])
    monkeypatch.setattr(nasa, "stream_download", lambda *args: pytest.fail("unexpected download"))
    assert nasa.main() == 0
    assert all(path.read_bytes() == data for path, data in old.items())
    (tmp_path / "sfsm_perc_025deg_GL.tif").unlink()
    with pytest.raises(SystemExit, match="Incomplete"):
        nasa.main()
    assert (tmp_path / "manifest.csv").read_bytes() == old[tmp_path / "manifest.csv"]


def test_missing_system_ca_uses_verified_bundle(monkeypatch):
    import ssl
    from types import SimpleNamespace

    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: SimpleNamespace(cafile=None))
    context = nasa.verified_tls_context()
    assert context.check_hostname
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.get_ca_certs()


def test_failure_on_last_download_does_not_mix_new_and_old_files(tmp_path, monkeypatch):
    for name in nasa.DEFAULT_URLS:
        (tmp_path / name).write_bytes(b"previous")

    def interrupted(url, path):
        path.write_bytes(b"partial")
        if "sfsm" in url:
            raise TimeoutError("disconnected")

    monkeypatch.setattr(nasa, "stream_download", interrupted)
    with pytest.raises(SystemExit, match="disconnected"):
        cli(tmp_path, monkeypatch)
    assert all((tmp_path / name).read_bytes() == b"previous" for name in nasa.DEFAULT_URLS)
    assert not (tmp_path / "nasa_grace.json").exists()


def test_repeat_keeps_archive_evidence_and_older_release_is_rejected(product, tmp_path, monkeypatch):
    assert cli(tmp_path, monkeypatch) == 0
    receipt = tmp_path / "nasa_grace.json"
    entry = json.loads(receipt.read_text())["releases"][0]
    assert nasa.receipt_bytes(receipt, entry) == receipt.read_bytes()
    entry["valid_period"] = "2019-12-31"
    with pytest.raises(ValueError, match="predates"):
        nasa.receipt_bytes(receipt, entry)
