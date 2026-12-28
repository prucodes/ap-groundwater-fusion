"""Freeze a three-calendar-month research issue in its origin month, or skip it. No backfills."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import ssl
import urllib.request
from zoneinfo import ZoneInfo
import certifi
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits
import local_telemetry as tele
import may_horizon as mh
import may_weather as wx

ROOT = mh.STORE / "forward"
IST = ZoneInfo("Asia/Kolkata")
VERSION = "may-horizon-1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_cpc(tmp, m):
    for var in wx.VARIABLES:
        key = m.strftime("%Y%m")
        nc = tmp / f"{key}-{var}.nc"
        with urllib.request.urlopen(
            wx.source(key, var),
            timeout=60,
            context=ssl.create_default_context(cafile=certifi.where()),
        ) as r:
            content = r.read(5_000_001)
            if len(content) > 5_000_000:
                raise ValueError("Unexpected CPC size")
            nc.write_bytes(content)
            nc.with_suffix(".hdr").write_text(
                f"Last-Modified: {r.headers['Last-Modified']}\n"
            )
    ids, _, areas = wx.geography()
    fields, receipt = wx.parse_issue(
        tmp, m, np.array([(p.centroid.y, p.centroid.x) for p in areas])
    )
    fields["mandal_id"] = [i["mandalId"] for i in ids]
    fields["t"] = m.ordinal
    return fields, receipt


def inputs(tmp, m):
    fields, receipts = download_cpc(tmp, m)
    if fields.available_day.max() > 24:
        raise ValueError("Seasonal issue was late")
    file = tmp / "cg26.csv"
    tele.fetch(tele.URLS[file.name], file)
    a = tele.read(tmp, through_day=24, names=[file.name])
    a = a[a.ok & (a.distance_m > 250) & a.month.eq(str(m))]
    if a.empty or a["last"].max().day > 24:
        raise ValueError("No timely CGWB data")
    return fields, receipts, a.drop(columns=["site"]), sha(file)


def read_archives(root):
    manifests = []
    for folder in sorted(root.glob("????-??")):
        doc = json.loads((folder / "issue.json").read_text())
        if (
            doc["origin"] != folder.name
            or doc["issued_ist"][:7] != folder.name
            or doc["target"] != str(pd.Period(folder.name, freq="M") + 3)
        ):
            raise ValueError("Invalid issue timing")
        for filename, digest in doc["files"].items():
            if sha(folder / filename) != digest:
                raise ValueError("Changed research record")
        manifests.append((folder, doc))
    return manifests


def make_calls(current, complete, weather, cut, kind):
    early = kind == "cg"
    # Even the input object passed to the estimator excludes later complete observations.
    known = complete[complete.t < cut]
    eligible = current[current.t <= cut] if early else known
    group, sites = mh.forecast(
        eligible,
        known,
        weather[weather.t <= cut],
        cut,
        daily=early,
        partial=early,
        lag=not early,
        intervals=True,
        ablate=False,
    )
    if group.last_label.max() >= cut:
        raise ValueError("Training after deadline")
    return group, sites


def issue(root, now, online):
    m = pd.Period(now.date(), freq="M")
    folder = root / str(m)
    if folder.exists() or now.day < 25 or not online:
        return False
    weather = mh.weather()
    partial = mh.network("early")
    metadata = {
        "version": VERSION,
        "origin": str(m),
        "target": str(m + 3),
        "research_only": True,
        "files": {},
    }
    with TemporaryDirectory(dir=root) as tmpdir:
        tmp = Path(tmpdir)
        stage = tmp / "issue"
        stage.mkdir()
        for saved, _ in read_archives(root):
            if (saved / "weather.csv").exists():
                w = pd.read_csv(saved / "weather.csv")
                if w.t.max() > weather.t.max():
                    weather = pd.concat([weather, w], ignore_index=True)
            if (saved / "day24.csv").exists():
                a = mh.positions(pd.read_csv(saved / "day24.csv"))
                if a.t.max() > partial.t.max():
                    partial = pd.concat([partial, a], ignore_index=True)
        if weather.t.max() < m.ordinal or partial.t.max() < m.ordinal:
            w, receipts, a, digest = inputs(tmp, m)
            w.to_csv(stage / "weather.csv", index=False, float_format="%.8f")
            a.to_csv(stage / "day24.csv", index=False, float_format="%.9f")
            metadata.update(telemetry_sha256=digest, cpc_sources=receipts)
            weather = pd.concat(
                [weather[weather.t < m.ordinal], pd.read_csv(stage / "weather.csv")],
                ignore_index=True,
            )
            partial = pd.concat(
                [
                    partial[partial.t < m.ordinal],
                    mh.positions(pd.read_csv(stage / "day24.csv")),
                ],
                ignore_index=True,
            )
        else:
            if m != pd.Period("2026-12", freq="M"):
                raise ValueError("Historical issuance disabled")
            metadata["initial_inputs"] = {
                p: sha(mh.STORE / p)
                for p in ["cpc.csv.gz", "cpc_vintages.csv", "day24.csv.gz"]
            }
        metadata["inputs"] = {
            str(p.relative_to(mh.HERE)): sha(p)
            for p in [
                mh.DATA / "cg_months.csv.gz",
                mh.DATA / "aquifers.csv",
                mh.HERE / "apwrims/apwrims_gw_history.csv",
            ]
        }
        for kind in ["cg", "state"]:
            archive = mh.network(kind)
            if kind == "state" and not (archive.t == m.ordinal - 1).any():
                metadata["state_skipped"] = "missing prior month"
                continue
            groups, sites = make_calls(partial, archive, weather, m.ordinal, kind)
            groups.to_csv(stage / f"{kind}.csv", index=False, float_format="%.9f")
            sites.to_csv(stage / f"{kind}-sites.csv", index=False, float_format="%.9f")
            metadata[kind] = len(groups)
        issued = datetime.now(IST)
        if issued.strftime("%Y-%m") != str(m):
            raise ValueError("Issue month has closed")
        metadata["issued_ist"] = issued.isoformat(timespec="seconds")
        metadata["files"] = {p.name: sha(p) for p in stage.iterdir()}
        (stage / "issue.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n"
        )
        stage.rename(folder)
    return True


def score(sites, reference, cut, asof):
    if asof <= cut + 3:
        return None
    truth = mh.labels(reference[reference.t <= cut + 3], sites)
    s = sites.merge(truth, on=mh.SITE, validate="1:1")
    s["covered"] = s.end_depth.between(s.low, s.high)
    g = s.groupby(mh.KEY)
    z = g.agg(
        paired=("actual", "count"),
        issued=("site", "size"),
        actual=("actual", "median"),
        predicted=("model", "median"),
        scenario=("scenario", "median"),
        level=("end_depth", "median"),
        predicted_level=("predicted_depth", "median"),
        last_week=("week", "median"),
        baseline=("start_depth", "median"),
        rock_share=("rock_share", "first"),
        fraction_covered=("covered", "mean"),
    )
    complete = z.paired == z.issued
    z["complete"] = complete
    z["fraction_covered"] = z.fraction_covered.where(complete)
    z["baseline_level_error"] = (z.baseline - z.level).abs().where(complete)
    z["event"] = z.actual.round(6).ge(2).where(complete)
    z["point_alert"] = z.predicted.round(6).ge(2)
    z["scenario_alert"] = z.scenario.round(6).ge(2)
    z["level_error"] = (z.predicted_level - z.level).abs().where(complete)
    z["change_error"] = (z.predicted - z.actual).abs().where(complete)
    z["week_error"] = (z.last_week - z.actual).abs().where(complete)
    z["scenario_error"] = (z.scenario - z.actual).abs().where(complete)
    return z.reset_index()


def run(online, root=ROOT):
    root.mkdir(exist_ok=True, parents=True)
    now = datetime.now(IST)
    with threadpool_limits(limits=1):
        issue(root, now, online)
    docs = read_archives(root)
    status = []
    scores = []
    for folder, meta in docs:
        for kind in ["cg", "state"]:
            if kind not in meta:
                continue
            forecast = pd.read_csv(folder / f"{kind}-sites.csv", dtype={"site": str})
            z = score(
                forecast,
                mh.network(kind),
                mh.period(meta["origin"]),
                mh.period(str(now.date())[:7]),
            )
            status.append(
                dict(
                    origin=meta["origin"],
                    target=meta["target"],
                    network=kind,
                    issued=meta[kind],
                    complete=0 if z is None else int(z.complete.sum()),
                    state="pending" if z is None else "review",
                )
            )
            if z is not None:
                issued = pd.read_csv(folder / f"{kind}.csv")
                z = z.merge(
                    issued[mh.KEY + ["risk", "watch", "top10"]],
                    on=mh.KEY,
                    validate="1:1",
                )
                scores.append(z.assign(network=kind, target=meta["target"]))
    if scores:
        pd.concat(scores).to_csv(root / "scores.csv", index=False, float_format="%.8f")
    (root / "status.json").write_text(json.dumps(status, indent=2) + "\n")
    print(status[-2:])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    run(p.parse_args().online)
