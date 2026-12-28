"""Build a dated, separate series and CWC map for each mandal. No forecast writes."""
import argparse
import hashlib
import json
import re
import ssl
import urllib.request
from pathlib import Path

import certifi
import geopandas as gp
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import Polygon

from series_quality import carried_forward_months

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app/data"
CACHE = ROOT / "data/raw/nwdp"
SOURCES = json.loads((ROOT / "phase3_levels/data/nwdp_sources.json").read_bytes())
# Local equal-area projection. Calculate the shares before simplifying the drawings.
CRS = "+proj=laea +lat_0=16 +lon_0=80 +datum=WGS84 +units=m"
BLOCK = "Block Name (as per LGD)"


def checked_file(folder, name, download):
    path = folder / name
    source = SOURCES[name]
    if download and not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(source["url"], context=ssl.create_default_context(cafile=certifi.where()),
                                    timeout=120) as response:
            payload = response.read()
        if hashlib.sha256(payload).hexdigest() != source["sha256"]:
            raise ValueError(f"Changed NWDP edition, review before updating {name}")
        path.write_bytes(payload)
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"Wrong NWDP file {name}")
    return path.resolve()


def norm(s):
    return re.sub("[^A-Z0-9]", "", str(s).upper()) if pd.notna(s) else ""


def geography():
    outlines = json.loads((APP / "ap_map_geometry.json").read_bytes())["mandals"]
    ids = [r["identity"] for r in json.loads((APP / "mandal_groundwater_records_v2.json").read_bytes())["records"]]
    aliases = pd.read_csv(ROOT / "phase3_levels/data/mandal_boundary_aliases.csv")
    names, areas = [], []
    for i, (f, row) in enumerate(zip(outlines, ids, strict=True)):
        if (row["districtName"], row["mandalName"]) != (f["d"], f["m"]):
            raise ValueError("Mandal identity order changed")
        accepted = {norm(f["m"])}
        for a in aliases[aliases.boundary_index == i].itertuples():
            if (a.boundary_district, a.boundary_mandal) == (f["d"], f["m"]):
                accepted.add(norm(a.mandal))
        names.append(accepted)
        areas.append(shapely.union_all([shapely.make_valid(Polygon(r)) for r in f["rings"]]))
    if len({r["mandalId"] for r in ids}) != len(ids) or any(a.area <= 0 for a in areas):
        raise ValueError("Unusable outlines")
    return ids, names, np.array(areas)


def unique_matches(sites, areas, names):
    ix, boundary = shapely.STRtree(areas).query(
        shapely.points(sites.Longitude, sites.Latitude), predicate="within")
    matches = sites.iloc[ix].assign(boundary=boundary)
    matches = matches[~matches.id.duplicated(keep=False)]
    agree = [norm(b) in names[i] for b, i in zip(matches[BLOCK], matches.boundary)]
    return matches.loc[agree, ["id", "boundary", "site"]]


def screen(raw):
    raw = raw.rename(columns={"Well ID": "id"}).copy()
    if not raw["State Name (as per LGD)"].eq("Andhra Pradesh").all() or raw.id.isna().any():
        raise ValueError("Expected identified AP wells")
    raw["month"] = pd.to_datetime(raw.Date, format="%d-%m-%Y").dt.strftime("%Y-%m")
    if raw.duplicated(["id", "month"]).any():
        raise ValueError("Duplicate well-month")
    sites = raw[["id", "Longitude", "Latitude", BLOCK]].drop_duplicates().copy()
    sites = sites[~sites.id.duplicated(False)].copy()
    sites["site"] = sites.groupby(["Longitude", "Latitude"]).ngroup()
    depth = pd.to_numeric(raw["Water Level"], errors="coerce")
    bottom = pd.to_numeric(raw["Well Depth, m"], errors="coerce")
    ok = depth.between(0, 60, inclusive="neither") & ~(bottom.gt(0) & depth.gt(bottom))
    clean = raw[ok].assign(depth=depth[ok])[["id", "month", "depth"]]
    repeated = carried_forward_months(
        {"mandal_uuid": k, "date": m, "level_mbgl": v} for k, m, v in clean.itertuples(index=False))
    clean = clean[~clean.month.isin(repeated)]
    return clean, sites, dict(rows=len(raw), wellIds=int(raw.id.nunique()), first=raw.month.min(),
                               last=raw.month.max(), depthRejected=int((~ok).sum()), copiedMonths=repeated,
                               copiedRows=int((ok & raw.month.isin(repeated)).sum()))


def archive(path, areas, names):
    raw = pd.read_csv(path, encoding="latin1", low_memory=False)
    clean, sites, audit = screen(raw)
    matches = unique_matches(sites, areas, names)
    obs = clean.merge(matches, on="id", validate="m:1")
    audit.update(included=len(obs), unmappedRows=len(clean) - len(obs), includedIds=int(obs.id.nunique()),
                 locations=int(obs.site.nunique()), mandals=int(obs.boundary.nunique()))
    return obs, audit


def monthly(obs):
    # A coordinate shared by several identifiers gets one vote in the median.
    by_site = obs.groupby(["boundary", "month", "site"], as_index=False).depth.median()
    return by_site.groupby(["boundary", "month"], as_index=False).agg(depth=("depth", "median"), n=("site", "size"))


def overlay(area, layer, tree, dimension):
    candidates = layer[tree.query(area)]
    cut = shapely.intersection(candidates, area)
    # A point touch cannot establish a canal, nor a line touch a command area.
    measure = shapely.area if dimension == 2 else shapely.length
    return shapely.union_all(cut[measure(cut) > 0])


def drawing(area, geometry, dimension):
    """Compact north-up local diagram, origin top left, in a 280 by 190 view box."""
    left, bottom, right, top = area.bounds
    scale = min(266 / (right - left), 176 / (top - bottom))
    def ring(line):
        xy = np.asarray(line.coords)
        x = 140 + (xy[:, 0] - (left + right) / 2) * scale
        y = 95 - (xy[:, 1] - (bottom + top) / 2) * scale
        return "M" + " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(x, y))
    def render(g):
        if g.is_empty:
            return ""
        if hasattr(g, "geoms"):
            return "".join(render(part) for part in g.geoms)
        if dimension == 2 and g.geom_type == "Polygon":
            return "".join(ring(r) + "Z" for r in [g.exterior, *g.interiors])
        return ring(g) if dimension == 1 and g.geom_type == "LineString" else ""
    return render(geometry.simplify(0.45 / scale))


def irrigation(files, areas):
    def layer(name, shp):
        g = gp.read_file(f"/vsizip/{files[name]}/{shp}.shp", engine="pyogrio",
                         where="state = 'Andhra Pradesh'").to_crs(CRS)
        if g.empty or not g.state.eq("Andhra Pradesh").all() or not g.is_valid.all():
            raise ValueError(f"Check geometry for {name}")
        return g
    networks = layer("canal.zip", "Canal_Network")
    projects = layer("cwc.zip", "Command_Area")
    if set(projects.status) != {"Completed", "OnGoing"}:
        raise ValueError("Unreviewed project status")
    lines, polygons = networks.geometry.to_numpy(), projects.geometry.to_numpy()
    lt, pt = shapely.STRtree(lines), shapely.STRtree(polygons)
    result = []
    for area in gp.GeoSeries(areas, crs=4326).to_crs(CRS):
        canals = overlay(area, lines, lt, 1)
        union = overlay(area, polygons, pt, 2)
        share = 100 * union.area / area.area
        if not 0 <= share <= 100.000001:
            raise ValueError("Implausible command overlap")
        result.append(dict(commandPct=round(share, 4), canals=canals.length > 0,
                           outline=drawing(area, area, 2), command=drawing(area, union, 2),
                           network=drawing(area, canals, 1)))
    return result, dict(features=len(lines), projects=len(polygons), ongoing=int((projects.status == "OnGoing").sum()),
                        withCanals=sum(r["canals"] for r in result), withCommand=sum(r["commandPct"] > 0 for r in result))


def build(folder, download):
    files = {name: checked_file(folder, name, download) for name in SOURCES}
    ids, names, areas = geography()
    obs, audit = archive(files["monthly.csv"], areas, names)
    history = monthly(obs)
    data, canals = irrigation(files, areas)
    detail, index = {}, {}
    for i, row in enumerate(ids):
        points = history[history.boundary == i]
        # Store only monthly medians and counts, never site identifiers or coordinates.
        csv = "".join(f"{p.month},{p.depth:.3f},{p.n}\n" for p in points.itertuples())
        r = data[i]
        key = row["mandalId"]
        detail[key] = {k: r[k] for k in ("outline", "command", "network")} | {"csv": csv}
        index[key] = {k: r[k] for k in ("commandPct", "canals")} | {"months": len(points)}
    if not len(obs) or not canals["withCanals"] or not canals["withCommand"]:
        raise ValueError("Empty archive or irrigation map")
    summary = dict(sources=SOURCES, archive=audit, irrigation=canals, mandals=index,
                   geometrySha256=hashlib.sha256((APP / "ap_map_geometry.json").read_bytes()).hexdigest())
    for file, payload in [("nwdp_context", summary), ("nwdp_detail", detail)]:
        (APP / f"{file}.json").write_text(json.dumps(payload, allow_nan=False, indent=1) + "\n")
    print(audit, canals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=CACHE)
    parser.add_argument("--download", action="store_true", help="Fetch missing pinned files from NWDP")
    args = parser.parse_args()
    build(args.folder, args.download)
