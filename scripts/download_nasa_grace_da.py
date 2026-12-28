#!/usr/bin/env python3
"""Download current NASA/NDMC GRACE-DA percentile GeoTIFFs.

The downloaded rasters are satellite/model percentile inputs only. They are not
groundwater-depth measurements and must not be converted to mbgl.
"""

from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
import shutil
import ssl
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data/raw/nasa/grace_da/current"
DEFAULT_DOWNLOAD_MANIFEST = DEFAULT_OUTPUT_DIR / "download_manifest.csv"
SOURCE_MANIFEST = REPO_ROOT / "data/source_manifest.csv"
RECEIPT = REPO_ROOT / "data/refresh_receipts/nasa_grace.json"
GLOBAL_DATA = "https://nasagrace.unl.edu/globaldata/"
NETCDF_URL = GLOBAL_DATA + "current/GRACEDADM_CLSM025_GL_7D.nc4"
DEFAULT_URLS = {
    "gws_perc_025deg_GL.tif": "https://nasagrace.unl.edu/globaldata/current/gws_perc_025deg_GL.tif",
    "rtzsm_perc_025deg_GL.tif": "https://nasagrace.unl.edu/globaldata/current/rtzsm_perc_025deg_GL.tif",
    "sfsm_perc_025deg_GL.tif": "https://nasagrace.unl.edu/globaldata/current/sfsm_perc_025deg_GL.tif",
}
DOWNLOAD_MANIFEST_COLUMNS = [
    "local_path",
    "source_url",
    "fetch_date",
    "file_size_bytes",
    "sha256",
    "tls_verified",
    "tls_fallback_reason",
    "data_label",
    "official_flag",
    "notes",
    "valid_period",
    "time_source_url",
]
SOURCE_MANIFEST_COLUMNS = [
    "source_name",
    "source_url",
    "license",
    "downloaded_or_created_date",
    "data_label",
    "official_flag",
    "notes",
]


@dataclass(frozen=True)
class DownloadResult:
    note: str
    tls_verified: bool
    tls_fallback_reason: str


def parse_name_url(values: list[str] | None) -> dict[str, str]:
    if not values:
        return {}
    parsed: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise SystemExit("--url values must use filename=url format.")
        filename, url = value.split("=", 1)
        filename = filename.strip()
        url = url.strip()
        if not filename or not url:
            raise SystemExit("--url values must include both filename and URL.")
        if Path(filename).name != filename or filename == "..":
            raise SystemExit("--url requires a plain filename.")
        parsed[filename] = url
    return parsed


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verified_tls_context() -> ssl.SSLContext | None:
    # Framework Python builds often ship with no CA file wired up
    # (ssl.get_default_verify_paths().cafile is None), which fails verification
    # against otherwise-valid hosts. Fall back to certifi's bundle: still fully
    # verified TLS, just a trust store that actually exists.
    if ssl.get_default_verify_paths().cafile:
        return None
    try:
        import certifi
    except ImportError:
        return None
    return ssl.create_default_context(cafile=certifi.where())


def stream_download(url: str, destination: Path, context: ssl.SSLContext | None = None) -> None:
    request = Request(url, headers={"User-Agent": "groundwater-fusion-layer/0.1"})
    if context is None:
        context = verified_tls_context()
    with urlopen(request, context=context, timeout=60) as response, destination.open("wb") as handle:
        if url.startswith(GLOBAL_DATA) and response.geturl() != url:
            raise RuntimeError("Unexpected GRACE-DA redirect")
        shutil.copyfileobj(response, handle)
        length = response.headers.get("Content-Length")
        if not handle.tell() or (length and handle.tell() != int(length)):
            raise RuntimeError("Empty or incomplete GRACE-DA response")


def download_file(url: str, destination: Path, overwrite: bool, allow_insecure_tls: bool = False) -> DownloadResult:
    if destination.exists() and not overwrite:
        print(f"Using existing file: {destination}")
        return DownloadResult(
            note="existing file reused; no network TLS verification performed in this run",
            tls_verified=False,
            tls_fallback_reason="existing file reused",
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_suffix(destination.suffix + ".tmp")
    try:
        stream_download(url, tmp_path)
    except HTTPError as error:
        if tmp_path.exists():
            tmp_path.unlink()
        raise RuntimeError(f"HTTP {error.code}: {error.reason}") from error
    except URLError as error:
        reason = str(error.reason)
        if "CERTIFICATE_VERIFY_FAILED" not in reason:
            if tmp_path.exists():
                tmp_path.unlink()
            raise RuntimeError(f"URL error: {error.reason}") from error

        if not allow_insecure_tls:
            if tmp_path.exists():
                tmp_path.unlink()
            raise RuntimeError(
                "TLS certificate verification failed. Fix local Python certificates/certifi and retry, "
                "or pass --allow-insecure-tls only for local reproducibility testing."
            ) from error

        print("TLS certificate verification failed; --allow-insecure-tls set, retrying with unverified TLS.")
        try:
            stream_download(url, tmp_path, context=ssl._create_unverified_context())
        except Exception as retry_error:
            if tmp_path.exists():
                tmp_path.unlink()
            raise RuntimeError(f"URL error after TLS fallback: {retry_error}") from retry_error
        result = DownloadResult(
            note="downloaded with explicit insecure TLS fallback",
            tls_verified=False,
            tls_fallback_reason="CERTIFICATE_VERIFY_FAILED",
        )
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    else:
        result = DownloadResult(
            note="downloaded with standard TLS verification",
            tls_verified=True,
            tls_fallback_reason="",
        )

    shutil.move(str(tmp_path), destination)
    return result


def verify_release(directory: Path, netcdf: Path, source_url: str) -> dict:
    """Read the model's point time, never a folder, issue, or HTTP date.

    A weekly rollover can occur between any two GETs. Compare every cell,
    including nodata, to the companion NetCDF before assigning its timestamp.
    """
    import netCDF4
    import numpy as np
    import rasterio

    with netCDF4.Dataset(netcdf) as model:
        time = model["time"]
        if time.dimensions != ("time",) or time.size != 1:
            raise ValueError("Expected one GRACE-DA time coordinate")
        instant = netCDF4.num2date(time[0], time.units.strip(), calendar=getattr(time, "calendar", "standard"))
        period = instant.strftime("%Y-%m-%d")
        if (instant.strftime("%Y%m%d") != str(time.begin_date)
                or instant.strftime("%H%M%S") != "000000"):
            raise ValueError("Conflicting GRACE-DA time metadata")
        if (not np.array_equal(model["lat"][:], np.arange(-59.875, 90, .25))
                or not np.array_equal(model["lon"][:], np.arange(-179.875, 180, .25))):
            raise ValueError("Unexpected GRACE-DA coordinates")
        hashes = {}
        for name in DEFAULT_URLS:
            variable = model[name.split("_")[0] + "_inst"]
            if (variable.dimensions != ("time", "lat", "lon")
                    or variable.cell_methods != "time: point" or variable.units != "%"):
                raise ValueError(f"Unexpected GRACE-DA variable for {name}")
            path = directory / name
            with rasterio.open(path) as raster:
                if (raster.driver != "GTiff" or raster.count != 1 or raster.crs != "EPSG:4326"
                        or raster.transform != rasterio.transform.from_origin(-180, 90, .25, .25)
                        or raster.nodata != -999 or raster.dtypes != ("float32",)):
                    raise ValueError(f"Unexpected GRACE-DA grid for {name}")
                grid = raster.read(1)
                valid = grid[grid != raster.nodata]
                if not valid.size or not np.all((valid >= 0) & (valid <= 100)):
                    raise ValueError(f"Invalid GRACE-DA percentiles for {name}")
                if not np.array_equal(grid, variable[0, ::-1, :].filled(-999)):
                    raise ValueError(f"GRACE-DA NetCDF does not match {name}")
            hashes[name] = sha256_file(path)
    release = {
        "valid_period": period,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "time_source_url": source_url,
        "time_source_sha256": sha256_file(netcdf),
        "raster_sha256": hashes,
    }
    if not valid_evidence(release):
        raise ValueError("Invalid GRACE-DA time or source")
    return release


def check_current(directory: Path) -> dict:
    netcdf = directory / "GRACEDADM_CLSM025_GL_7D.nc4"
    stream_download(NETCDF_URL, netcdf)
    return verify_release(directory, netcdf, NETCDF_URL)


def valid_evidence(entry: dict) -> bool:
    url = entry["time_source_url"]
    period = date.fromisoformat(entry["valid_period"])
    checked = datetime.fromisoformat(entry["checked_at"])
    hashes = entry["raster_sha256"]
    return (
        (url == NETCDF_URL or re.fullmatch(
            re.escape(GLOBAL_DATA) + r"(\d{8})/GRACEDADM_CLSM025_GL_7D\.A\1\.020\.nc4", url
        ) is not None)
        and period.isoformat() == entry["valid_period"]
        and period <= checked.date() <= datetime.now(timezone.utc).date()
        and set(hashes) == set(DEFAULT_URLS)
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in [entry["time_source_sha256"], *hashes.values()])
    )


def receipt_bytes(path: Path, release: dict) -> bytes:
    # The separately sampled district release can lag the rolling current URL.
    # Retain earlier evidence so a failed resample cannot undate the old inputs.
    entries = json.loads(path.read_text())["releases"] if path.exists() else []
    if any(r["valid_period"] > release["valid_period"] for r in entries):
        raise ValueError("GRACE-DA release predates the last verified model time")
    # A fresh GET advances checked_at even if the grids have not changed.
    # Keep the stable archive URL when its NetCDF is byte-identical.
    previous = []
    for entry in entries:
        if entry["raster_sha256"] != release["raster_sha256"]:
            previous.append(entry)
        elif entry["valid_period"] != release["valid_period"]:
            raise ValueError("Ambiguous GRACE-DA time for identical grids")
        elif entry["time_source_sha256"] == release["time_source_sha256"]:
            release = {**release, "time_source_url": entry["time_source_url"]}
    receipt = {
        "time_basis": "NetCDF time coordinate (time: point), checked against begin_date and all three GeoTIFF grids.",
        "releases": [release, *previous],
    }
    return (json.dumps(receipt, indent=2) + "\n").encode()


def publish_files(files: dict[Path, bytes]) -> None:
    """Prepare all siblings before replacement and roll back on a write error."""
    with ExitStack() as stack:
        staged = {}
        backups = {}
        for path, data in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            folder = Path(stack.enter_context(TemporaryDirectory(dir=path.parent)))
            staged[path] = folder / "new"
            staged[path].write_bytes(data)
            if path.exists():
                backups[path] = folder / "previous"
                shutil.copy2(path, backups[path])
        replaced = []
        try:
            for path, temporary in staged.items():
                temporary.replace(path)
                replaced.append(path)
        except BaseException:
            for path in reversed(replaced):
                if path in backups:
                    backups[path].replace(path)
                else:
                    path.unlink(missing_ok=True)
            raise


def display_path(local_path: Path) -> str:
    try:
        return str(local_path.relative_to(REPO_ROOT))
    except ValueError:
        return str(local_path)


def build_manifest_row(
    local_path: Path,
    source_url: str,
    download_note: str = "downloaded",
    tls_verified: bool = True,
    tls_fallback_reason: str = "",
) -> dict[str, str]:
    local_path_text = display_path(local_path)

    # A reused file was not fetched today; stamping today's date would
    # misreport provenance. Fall back to the file's own mtime.
    if "existing file reused" in download_note:
        fetch_date = date.fromtimestamp(local_path.stat().st_mtime)
    else:
        fetch_date = date.today()

    return {
        "local_path": local_path_text,
        "source_url": source_url,
        "fetch_date": str(fetch_date),
        "file_size_bytes": str(local_path.stat().st_size),
        "sha256": sha256_file(local_path),
        "tls_verified": str(tls_verified).lower(),
        "tls_fallback_reason": tls_fallback_reason,
        "data_label": "satellite-model",
        "official_flag": "false",
        "notes": (
            "NASA/NDMC GRACE-DA percentile GeoTIFF; supporting satellite/model signal only, "
            f"not groundwater depth; {download_note}."
        ),
    }


def write_download_manifest(rows: list[dict[str, str]], manifest_path: Path) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=DOWNLOAD_MANIFEST_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_source_manifest(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def update_source_manifest(download_rows: list[dict[str, str]], manifest_path: Path) -> None:
    rows = read_source_manifest(manifest_path)
    by_name = {row["source_name"]: row for row in rows if row.get("source_name")}
    ordered_names = [row["source_name"] for row in rows if row.get("source_name")]

    for row in download_rows:
        raster_name = Path(row["local_path"]).name
        source_name = f"NASA/NDMC GRACE-DA current {raster_name}"
        by_name[source_name] = {
            "source_name": source_name,
            "source_url": row["source_url"],
            "license": "Public NASA/NDMC data terms vary by product",
            "downloaded_or_created_date": row["fetch_date"],
            "data_label": "satellite-model",
            "official_flag": "false",
            "notes": (
                f"Local path: {row['local_path']}; sha256: {row['sha256']}; "
                "percentile raster only, not groundwater depth."
            ),
        }
        if source_name not in ordered_names:
            ordered_names.append(source_name)

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_MANIFEST_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for source_name in ordered_names:
            writer.writerow(by_name[source_name])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--source-manifest", type=Path)
    parser.add_argument(
        "--url",
        action="append",
        default=None,
        help="Override or add a raster URL using filename=url. Repeat for multiple files.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Re-download files even if they already exist.")
    parser.add_argument(
        "--allow-insecure-tls",
        action="store_true",
        help="Retry with unverified TLS only if normal certificate verification fails. Use only for local reproducibility testing.",
    )
    args = parser.parse_args()
    args.manifest = args.manifest or args.output_dir / DEFAULT_DOWNLOAD_MANIFEST.name
    if args.source_manifest is None:
        args.source_manifest = (SOURCE_MANIFEST if args.output_dir.resolve() == DEFAULT_OUTPUT_DIR
                                else args.output_dir / SOURCE_MANIFEST.name)
    return args


def main() -> int:
    args = parse_args()
    urls = {**DEFAULT_URLS, **parse_name_url(args.url)}

    existing = [name for name in urls if (args.output_dir / name).exists()]
    if existing and not args.overwrite:
        if len(existing) != len(urls):
            raise SystemExit("Incomplete local GRACE-DA set. Use --overwrite to retrieve a complete release.")
        print("Using existing GRACE-DA files. Keeping original manifests and dates.")
        return 0

    canonical = args.output_dir.resolve() == DEFAULT_OUTPUT_DIR
    receipt = RECEIPT if canonical else args.output_dir / "nasa_grace.json"
    official = all(urls[name] == url for name, url in DEFAULT_URLS.items())
    if canonical and (not official or args.allow_insecure_tls):
        raise SystemExit("Use a separate --output-dir for custom URLs or local TLS tests.")
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        files = {}
        rows = []
        for name, url in urls.items():
            path = directory / name
            try:
                result = download_file(url, path, True, args.allow_insecure_tls)
            except Exception as error:
                raise SystemExit(f"Failed to download GRACE-DA {name}: {error}") from error
            row = build_manifest_row(path, url, result.note, result.tls_verified, result.tls_fallback_reason)
            destination = args.output_dir / name
            row["local_path"] = display_path(destination)
            rows.append(row)
            files[destination] = path.read_bytes()

        if official and all(row["tls_verified"] == "true" for row in rows):
            release = check_current(directory)
            for row in rows:
                if Path(row["local_path"]).name in DEFAULT_URLS:
                    row.update(valid_period=release["valid_period"], time_source_url=NETCDF_URL,
                               fetch_date=release["checked_at"][:10])
            files[receipt] = receipt_bytes(receipt, release)
            print(f"Verified GRACE-DA model time {release['valid_period']} against all three grids")
        else:
            print("Custom or unverified inputs. No GRACE-DA validity evidence generated.")

        manifest = directory / "download.csv"
        source = directory / "sources.csv"
        write_download_manifest(rows, manifest)
        if args.source_manifest.exists():
            shutil.copyfile(args.source_manifest, source)
        update_source_manifest(rows, source)
        files[args.manifest] = manifest.read_bytes()
        files[args.source_manifest] = source.read_bytes()
        publish_files(files)
    print(f"Wrote NASA download manifest to {args.manifest}")
    print(f"Updated source manifest at {args.source_manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
