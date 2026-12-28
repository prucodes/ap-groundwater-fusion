"""Versioned FAO WaPOR observations for the fixed 19-mandal research sample."""

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import ssl
import tempfile
from pathlib import Path
from urllib.request import urlopen

import certifi
import numpy as np
import rasterio
from rasterio.windows import Window

HERE = Path(__file__).resolve().parent
DATA = HERE / "data/monthly_pumping"
BUCKET = "fao-gismgr-wapor-3-data"
PREFIX = "DATA/WAPOR-3/MAPSET/L1-AETI-M/WAPOR-3.L1-AETI-M."
CATALOGUE = (
    "https://storage.googleapis.com/storage/v1/b/"
    + BUCKET
    + "/o?prefix="
    + PREFIX
    + "&fields=items(name,size,generation,timeCreated,md5Hash,updated),nextPageToken"
)
WINDOW = Window(87756, 24985, 1161, 1092)
TRANSFORM = rasterio.Affine(360 / 122880, 0, -180, 0, -360 / 122880, 90)
REGION = rasterio.windows.transform(WINDOW, TRANSFORM)
SHAPE = (int(WINDOW.height), int(WINDOW.width))


def now():
    return dt.datetime.now(dt.UTC).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def discover():
    with urlopen(
        CATALOGUE,
        timeout=45,
        context=ssl.create_default_context(cafile=certifi.where()),
    ) as f:
        listing = json.load(f)
    if listing.get("nextPageToken"):
        raise ValueError("Check catalogue size")
    found = {}
    for item in listing["items"]:
        match = re.fullmatch(re.escape(PREFIX) + r"(\d{4}-\d\d)\.tif", item["name"])
        if match:
            month = match[1]
            dt.date.fromisoformat(month + "-01")
            if month in found or not re.fullmatch(r"\d+", item["generation"]):
                raise ValueError("Ambiguous satellite release")
            found[month] = item
    if not found:
        raise ValueError("Empty satellite catalogue")
    return found


def read(month, item, cache):
    url = (
        "https://storage.googleapis.com/"
        + BUCKET
        + "/"
        + item["name"]
        + "?generation="
        + item["generation"]
    )
    stem = cache / (month + "-" + item["generation"])
    meta = stem.with_suffix(".json")
    binary = stem.with_suffix(".npy")
    if not meta.exists():
        with (
            rasterio.Env(
                GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                CURL_CA_BUNDLE=certifi.where(),
                GDAL_HTTP_TIMEOUT="50",
                GDAL_HTTP_MAX_RETRY="2",
                GDAL_HTTP_RETRY_DELAY="1",
            ),
            rasterio.open(url) as ds,
        ):
            if not (
                ds.shape == (61440, 122880)
                and ds.transform == TRANSFORM
                and ds.crs.to_epsg() == 4326
                and ds.scales == (0.1,)
                and ds.offsets == (0.0,)
                and ds.nodata == -9999
                and ds.dtypes == ("int16",)
            ):
                raise ValueError("Review WaPOR units, scale or grid")
            raw = ds.read(1, window=WINDOW)
        if raw.shape != SHAPE or not np.any(raw > 0):
            raise ValueError("No observations")
        receipt = {
            "month": month,
            "url": url,
            "created": item["timeCreated"],
            "updated": item["updated"],
            "generation": item["generation"],
            "object_md5_base64": item["md5Hash"],
            "retrieved": now(),
            "region_sha256": digest(raw.astype("<i2").tobytes()),
        }
        np.save(binary, raw)
        meta.write_text(json.dumps(receipt))
    receipt = json.loads(meta.read_bytes())
    raw = np.load(binary, allow_pickle=False)
    if (
        raw.shape != SHAPE
        or receipt["url"] != url
        or receipt["region_sha256"] != digest(raw.astype("<i2").tobytes())
    ):
        raise ValueError("Changed regional cache")
    return raw, receipt


def cohort():
    import pandas as pd

    c = pd.read_csv(HERE / "data/source_evidence/study/mandal_coverage.csv")
    keep = (
        c.mapped_rock
        & c.cg_matched_locations.gt(0)
        & c.annual_irrigation_estimate_ham.notna()
    )
    c = c[
        keep
        & (
            c.central_utility_month_leads.gt(0)
            | c.quarters_with_electricity_name_lead.gt(0)
        )
    ]
    if len(c) != 19 or not c.boundary.is_unique:
        raise ValueError("Change in the frozen sample")
    return c


def build_masks(path, commands):
    """Use the native WorldCereal classification, no averaging over non-crop pixels."""
    import contextlib

    import build_nwdp as nw
    import geopandas as gp
    import shapely
    from rasterio.features import rasterize

    ids, _, shapes = nw.geography()
    if digest(commands.read_bytes()) != nw.SOURCES["cwc.zip"]["sha256"]:
        raise ValueError("Review command area revision")
    layers = gp.read_file(
        "zip://" + str(commands.absolute()),
        where="state='Andhra Pradesh'",
        engine="pyogrio",
    ).to_crs(4326)
    if not layers.is_valid.all() or set(layers.status) != {"Completed", "OnGoing"}:
        raise ValueError("Review project status")
    projects = []
    c = cohort()
    masks = {}
    files = {}
    with contextlib.ExitStack() as stack:
        rasters = []
        for zone in ("28107", "28122", "11047"):
            [src] = list(
                path.glob(zone + "_tc-maize-main_irrigation_*_classification.tif")
            )
            files[src.name] = hashlib.file_digest(
                stack.enter_context(src.open("rb")), "sha256"
            ).hexdigest()
            d = stack.enter_context(rasterio.open(src))
            if d.crs.to_epsg() != 4326 or d.transform.b or d.transform.d:
                raise ValueError("Check WorldCereal grid")
            rasters.append(d)
        for rec in c.itertuples():
            if ids[rec.boundary]["mandalId"] != rec.mandal_id:
                raise ValueError("Review boundary assignment")
            geom = shapes[rec.boundary]
            counts = np.zeros((5, *SHAPE), dtype=np.uint32)
            overlap = layers[layers.intersects(geom)]
            ink = []
            for row in overlap.sort_values("status", ascending=False).itertuples():
                part = shapely.intersection(geom, row.geometry)
                if part.area > 0:
                    ink.append((part, 1 if row.status == "Completed" else 2))
                    projects.append(
                        {
                            "boundary": rec.boundary,
                            "mandal": rec.mandal,
                            "project": row.prj_name.strip(),
                            "map_status": row.status,
                        }
                    )
            for d in rasters:
                win = rasterio.windows.from_bounds(*geom.bounds, d.transform)
                if not rasterio.windows.intersect(win, Window(0, 0, d.width, d.height)):
                    continue
                win = (
                    win.intersection(Window(0, 0, d.width, d.height))
                    .round_offsets()
                    .round_lengths()
                )
                tf = d.window_transform(win)
                raw = d.read(1, window=win)
                inside = rasterize(
                    [(geom, 1)], out_shape=raw.shape, transform=tf, dtype="uint8"
                ).astype(bool)
                if not np.isin(raw[inside], [0, 100, 254, 255]).all():
                    raise ValueError("Review irrigation classes")
                commands_grid = (
                    rasterize(ink, out_shape=raw.shape, transform=tf, dtype="uint8")
                    if ink
                    else np.zeros_like(raw)
                )
                x = (
                    tf.c + tf.a * (np.arange(raw.shape[1]) + 0.5) - REGION.c
                ) / REGION.a
                y = (
                    tf.f + tf.e * (np.arange(raw.shape[0]) + 0.5) - REGION.f
                ) / REGION.e
                if (
                    x.min() < 0
                    or x.max() >= SHAPE[1]
                    or y.min() < 0
                    or y.max() >= SHAPE[0]
                ):
                    raise ValueError("Satellite extent changed")
                index = y.astype(int)[:, None] * SHAPE[1] + x.astype(int)[None, :]
                for pos, code in enumerate([100, 0, 254]):
                    counts[pos] += (
                        np.bincount(
                            index[inside & (raw == code)], minlength=np.prod(SHAPE)
                        )
                        .reshape(SHAPE)
                        .astype(np.uint32)
                    )
                for cat in (1, 2):
                    counts[cat + 2] += (
                        np.bincount(
                            index[inside & (raw == 100) & (commands_grid == cat)],
                            minlength=np.prod(SHAPE),
                        )
                        .reshape(SHAPE)
                        .astype(np.uint32)
                    )
            valid = counts[:3].sum(axis=0)
            if not valid.any() or valid.max() > 1600:
                raise ValueError("Missing or overlapping zones")
            ix = np.flatnonzero(valid)
            cells = counts.reshape((5, -1))[:, ix]
            masks[str(rec.boundary)] = np.vstack([ix, cells]).astype(np.uint32)
            print(rec.mandal, cells.sum(axis=1), valid.max(), flush=True)
    with (DATA / "command_projects.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(projects[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(projects)
    out = DATA / "land.npz"
    np.savez_compressed(out, **masks)
    files[out.name] = digest(out.read_bytes())
    (DATA / "land.json").write_text(json.dumps(files, indent=2) + "\n")


def summary(raw, mask):
    """Weighted estimates use all crop pixels. Pure groups use only >=60% of a nominal cell."""
    ix, irr, rain, other, done, ongoing = mask.astype(np.int64)
    outside = irr - done - ongoing
    if (outside < 0).any():
        raise ValueError("Overlapping commands")
    lat = REGION.f + REGION.e * (ix // SHAPE[1] + 0.5)
    area = np.cos(np.radians(lat))
    depth = raw.ravel()[ix].astype(float) * 0.1
    good = (depth >= 0) & (depth <= 600)
    record = {}
    # Use the 90th percentile of populated pixel counts to approximate a full cell.
    n = irr + rain + other
    nominal = np.quantile(n, 0.9)
    for name, w in (
        ("irrigated", irr),
        ("rainfed", rain),
        ("outside_command", outside),
        ("completed_command", done),
        ("pure_irrigated", irr >= 0.60 * nominal),
        ("pure_rainfed", rain >= 0.60 * nominal),
    ):
        weights = w * area
        ok = good & (w > 0)
        fraction = weights[ok].sum() / weights.sum() if weights.sum() else 0
        retained = ok.sum() >= 20 and fraction >= 0.90
        record[name + "_cells"] = int(ok.sum())
        record[name + "_coverage"] = round(float(fraction), 5)
        record[name + "_mm"] = (
            round(float(np.average(depth[ok], weights=weights[ok])), 4)
            if retained
            else None
        )
    record["irrigated_crop_fraction"] = (
        round(float(np.dot(irr, area) / np.dot(irr + rain, area)), 6)
        if (irr + rain).sum()
        else None
    )
    for label, w in (("completed", done), ("ongoing", ongoing), ("outside", outside)):
        record[label + "_fraction"] = (
            round(float(np.dot(w, area) / np.dot(irr, area)), 6) if irr.sum() else None
        )
    return record


def aggregate(raw, receipt, folder=DATA):
    path = folder / "land.npz"
    mask_hash = digest(path.read_bytes())
    if mask_hash != json.loads((folder / "land.json").read_bytes())[path.name]:
        raise ValueError("Changed crop map")
    with np.load(path, allow_pickle=False) as masks:
        rows = [
            dict(boundary=int(key), **summary(raw, masks[key])) for key in masks.files
        ]
    if sorted(row["boundary"] for row in rows) != sorted(cohort().boundary):
        raise ValueError("Unexpected target areas")
    return {"receipt": receipt, "mask_sha256": mask_hash, "rows": rows}


def all_versions(folder=DATA):
    for f in sorted((folder / "satellite").glob("*.json")):
        yield json.loads(f.read_bytes())


def collect(items, cache, folder=DATA):
    target = folder / "satellite"
    target.mkdir(parents=True, exist_ok=True)
    for m, obj in sorted(items.items(), reverse=True):
        if m < "2019-01" or m >= dt.datetime.now(
            dt.timezone(dt.timedelta(hours=5, minutes=30))
        ).strftime("%Y-%m"):
            continue
        name = target / (m + "-" + obj["generation"] + ".json")
        if name.exists():
            continue
        raw, receipt = read(m, obj, cache)
        record = aggregate(raw, receipt, folder)
        with name.open("x") as stream:
            stream.write(
                json.dumps(record, allow_nan=False, separators=(",", ":")) + "\n"
            )
        print("Recorded satellite month", m, obj["generation"])


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--zones", type=Path)
    args.add_argument("--commands", type=Path)
    args.add_argument("--cache", type=Path)
    args.add_argument("--online", action="store_true")
    opts = args.parse_args()
    if opts.zones:
        build_masks(opts.zones, opts.commands)
    if opts.online:
        with tempfile.TemporaryDirectory() as tmp:
            items = discover()
            checked = dt.datetime.now(dt.UTC)
            checks = DATA / "catalogues"
            checks.mkdir(exist_ok=True)
            # Record even a successful check with no new files.
            name = checks / (checked.strftime("%Y%m%dT%H%M%S%fZ") + ".json")
            with name.open("x") as f:
                json.dump(
                    {
                        "checked_utc": checked.isoformat(),
                        "generations": {
                            m: r["generation"]
                            for m, r in items.items()
                            if m >= "2019-01"
                        },
                    },
                    f,
                    sort_keys=True,
                )
                f.write("\n")
            collect(items, opts.cache or Path(tmp))
