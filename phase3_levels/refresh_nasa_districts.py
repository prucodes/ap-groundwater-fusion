"""Refresh district centres from one verified NASA/NDMC release.

The downloader handles verified TLS (including its certifi fallback) and matches
three GeoTIFFs to the model's timestamped NetCDF variables before publication.
"""
import argparse
import json
import subprocess
import sys

from refresh_nasa_grace import APP, RASTERS, grace, grace_valid_period, sample_release


def refresh(app=APP, directory=grace.DEFAULT_OUTPUT_DIR, receipt=grace.RECEIPT):
    hashes = {name: grace.sha256_file(directory / name) for name in RASTERS}
    matches = [r for r in json.loads(receipt.read_text())["releases"]
               if grace.valid_evidence(r) and r["raster_sha256"] == hashes]
    if len(matches) != 1:
        raise ValueError("Unverified or ambiguous GRACE-DA release")
    release = matches[0]
    table = app / "satellite_station_samples.json"
    provenance = app / "nasa_provenance.json"
    geometry = app / "ap_district_geometry.json"
    samples = json.loads(table.read_text())
    prov = json.loads(provenance.read_text())
    previous = grace_valid_period(prov, receipt)
    if previous and previous > release["valid_period"]:
        raise ValueError("GRACE-DA publication would regress")
    geo = json.loads(geometry.read_text())
    districts = {d["d"]: d for d in geo["districts"]}
    if (len(districts) != len(geo["districts"]) or len(districts) != len(samples)
            or set(districts) != {s["district_name"] for s in samples}):
        raise ValueError("District centres do not match the sample table")
    for s in samples:
        lon, lat = districts[s["district_name"]]["c"]
        s.update(longitude=str(lon), latitude=str(lat))
    sample_release(directory, samples, prov, release)
    for sample in samples:
        row = districts[sample["district_name"]]
        for field in RASTERS.values():
            row[field.replace("groundwater", "gw")] = float(sample[field])
    for field in ("gw_percentile", "rootzone_percentile", "surface_percentile"):
        if field in geo.get("layers", {}):
            values = [d[field] for d in districts.values()]
            geo["layers"][field].update(min=min(values), max=max(values))
    if grace_valid_period(prov, receipt) != release["valid_period"]:
        raise ValueError("Model time could not be verified")
    grace.publish_files({geometry: json.dumps(geo).encode(), table: json.dumps(samples, indent=2).encode(),
                         provenance: json.dumps(prov, indent=2).encode()})
    print(f"Sampled {len(samples)} district centres for {release['valid_period']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloaded", action="store_true", help="Use the weekly job's verified download")
    parser.add_argument("--defer-publish", action="store_true", help="Weekly pipeline publishes V2 after fitting")
    args = parser.parse_args()
    if not args.downloaded:
        subprocess.run([sys.executable, str(grace.REPO_ROOT / "scripts/download_nasa_grace_da.py"),
                        "--overwrite"], check=True)
    refresh()
    if not args.defer_publish:
        subprocess.run([sys.executable, str(grace.REPO_ROOT / "phase3_levels/build_real_app_data.py")], check=True)
