"""Validate the NASA/NDMC GRACE-DA release and sample the existing points.

The weekly district writer has its own sampling path. Its publisher can call
grace_valid_period(provenance) to resolve a date without a network request.
"""
import argparse
import json
import math
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import download_nasa_grace_da as grace

APP = ROOT / "app/data"
RASTERS = {
    "gws_perc_025deg_GL.tif": "groundwater_percentile",
    "rtzsm_perc_025deg_GL.tif": "rootzone_percentile",
    "sfsm_perc_025deg_GL.tif": "surface_percentile",
}


def grace_valid_period(provenance, receipt_path=grace.RECEIPT):
    """Only a complete, unambiguous hash match can date the published rasters."""
    try:
        fetched = date.fromisoformat(provenance["fetch_date"])
        if fetched > datetime.now(timezone.utc).date():
            return None
        rows = provenance["rasters"]
        if len(rows) != len(RASTERS):
            return None
        hashes = {r["raster_name"]: r["sha256_short"] for r in rows}
        if set(hashes) != set(RASTERS):
            return None
        entries = json.loads(Path(receipt_path).read_text())["releases"]
        dates = {
            entry["valid_period"] for entry in entries
            if grace.valid_evidence(entry)
            and all(entry["raster_sha256"][name][:12] == digest for name, digest in hashes.items())
        }
        if len(dates) == 1:
            period = dates.pop()
            if period <= fetched.isoformat() and all(
                row["fetch_date"] == fetched.isoformat()
                and row.get("source_url", grace.DEFAULT_URLS[row["raster_name"]]) == grace.DEFAULT_URLS[row["raster_name"]]
                for row in rows
            ):
                return period
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def sample_release(directory, samples, prov, release):
    import rasterio

    rows = {r["raster_name"]: r for r in prov["rasters"]}
    if not samples or set(rows) != set(RASTERS) or len(prov["rasters"]) != len(RASTERS):
        raise ValueError("Incomplete GRACE-DA sample points or raster metadata")
    points = [(float(s["longitude"]), float(s["latitude"])) for s in samples]
    if not all(-180 <= lon < 180 and -60 < lat <= 90 for lon, lat in points):
        raise ValueError("GRACE-DA sample point outside the raster")
    today = release["checked_at"][:10]
    for name, field in RASTERS.items():
        path = directory / name
        with rasterio.open(path) as dataset:
            values = []
            for sample, pixel in zip(samples, dataset.sample(points, masked=True), strict=True):
                if pixel.mask.any() or not math.isfinite(pixel[0]) or not 0 <= pixel[0] <= 100:
                    raise ValueError(f"Missing or invalid {name} sample at {sample['station_id']}")
                value = round(float(pixel[0]), 1)
                sample[field] = str(value)
                values.append(value)
            rows[name].update(
                source_url=grace.DEFAULT_URLS[name], fetch_date=today,
                file_size_kb=round(path.stat().st_size / 1024),
                sha256_short=release["raster_sha256"][name][:12],
                min=min(values), mean=round(sum(values) / len(values), 2), max=max(values),
                count=len(values), width=str(dataset.width), height=str(dataset.height),
            )
    for sample in samples:
        sample["satellite_sample_date_or_fetch_date"] = today
    prov.update(fetch_date=today, station_points_sampled=len(samples), total_null_or_nodata_samples=0)


def refresh(app=APP, receipt_path=grace.RECEIPT, *, check_only=False):
    sample_path = app / "satellite_station_samples.json"
    provenance_path = app / "nasa_provenance.json"
    samples = json.loads(sample_path.read_text())
    prov = json.loads(provenance_path.read_text())
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        for name, url in grace.DEFAULT_URLS.items():
            grace.stream_download(url, directory / name)
        release = grace.check_current(directory)
        sample_release(directory, samples, prov, release)
        print(f"GRACE-DA model valid {release['valid_period']}, checked {release['checked_at']}, "
              f"{len(samples)} points per raster")
        if check_only:
            return
        # Avoid changing the date for the publisher's still-older district values.
        geometry = app / "ap_district_geometry.json"
        if geometry.exists():
            districts = {d["d"]: d for d in json.loads(geometry.read_text())["districts"]}
            if len(samples) != len(districts) or {s["district_name"] for s in samples} != set(districts):
                raise ValueError("Incomplete GRACE-DA district coverage")
            for sample in samples:
                district = districts.get(sample["district_name"])
                if not district or any(
                    district.get(field.replace("groundwater", "gw")) != float(sample[field])
                    for field in RASTERS.values()
                ):
                    raise ValueError("District values differ. Run the district refresh to update them together.")
        grace.publish_files({
            sample_path: json.dumps(samples, indent=2).encode(),
            provenance_path: json.dumps(prov, indent=2).encode(),
            receipt_path: grace.receipt_bytes(receipt_path, release),
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Validate and sample without writing files.")
    refresh(check_only=parser.parse_args().check_only)


if __name__ == "__main__":
    main()
