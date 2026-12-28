"use client";

import { useMemo, useState } from "react";
import { csvBanner, downloadCsv } from "../lib/csv";
import { IconDownload } from "./icons";
import styles from "./MandalArchive.module.css";

const label = (period: string) => new Date(period + "-01T00:00:00Z").toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });

function chart(csv: string) {
  const months = csv.trim().split("\n").map(line => {
    const [month, depth, sites] = line.split(",");
    const [year, number] = month.split("-").map(Number);
    return { month, depth: Number(depth), sites: Number(sites), time: year * 12 + number };
  });
  const first = months[0], last = months[months.length - 1];
  const limit = Math.ceil(Math.max(...months.map(p => p.depth)) / 5) * 5;
  const x = (time: number) => first === last ? 210 : 8 + (time - first.time) * 404 / (last.time - first.time);
  const points = months.map(p => ({ ...p, x: x(p.time), y: 6 + 118 * p.depth / limit }));
  // Calendar spacing and separate segments preserve holes, including the screened month.
  const path = points.map((p, i) => (points[i - 1]?.time === p.time - 1 ? "L" : "M") + p.x.toFixed(2) + " " + p.y.toFixed(2)).join("");
  const isolated = points.filter((p, i) => points[i - 1]?.time !== p.time - 1 && points[i + 1]?.time !== p.time + 1);
  return { first, last, limit, points, path, isolated };
}

export function WellHistory({ csv, id, source }: { csv: string; id: string; source: string }) {
  const { first, last, limit, points, path, isolated } = useMemo(() => chart(csv), [csv]);
  const [position, select] = useState(points.length - 1);
  const p = points[position] ?? points[points.length - 1];
  const description = label(p.month) + " · " + p.depth.toFixed(2) + " m · " + p.sites + (p.sites === 1 ? " site" : " sites");
  function save() {
    const banner = csvBanner(["AP Ground Water Department via National Water Data Portal · " + source,
      "Mandal " + id + " · archived monthly medians of site medians. Missing months omitted.",
      "Site counts are distinct coordinates. The observing sites can change over time."]);
    downloadCsv(id + "-well-history.csv", banner + "\nmonth,median_depth_m_below_ground,locations\n" + csv);
  }
  return <>
    <div className={styles.value} aria-live="polite">{description}</div>
    <div className={styles.plot}>
      <div className={styles.axis}><span>0 m</span><span>{limit} m</span></div>
      <svg viewBox="0 0 420 130" preserveAspectRatio="none" role="img" aria-label="Median depth below ground. A lower point means deeper groundwater. Gaps indicate missing or excluded months.">
        {[6, 65, 124].map(y => <path key={y} d={"M0 " + y + "h420"} stroke="var(--line)" strokeDasharray="4 3" />)}
        <path d={path} stroke="var(--teal)" strokeWidth="1.7" vectorEffect="non-scaling-stroke" fill="none" />
        {isolated.map(q => <circle key={q.month} cx={q.x} cy={q.y} r="2" fill="var(--teal)" />)}
        <path d={"M" + p.x + " 0v130"} stroke="var(--muted)" strokeDasharray="3 3" />
        <circle cx={p.x} cy={p.y} r="5" fill="var(--teal)" stroke="var(--card)" strokeWidth="2" />
      </svg>
    </div>
    <div className={styles.range}><span>{label(first.month)}</span><span>{label(last.month)}</span></div>
    {points.length > 1 && <input type="range" min={first.time} max={last.time} value={p.time}
      aria-label="Explore archived well depths" aria-valuetext={description}
      onKeyDown={e => {
        if (!["ArrowLeft", "ArrowDown", "ArrowRight", "ArrowUp"].includes(e.key)) return;
        e.preventDefault();
        select(Math.max(0, Math.min(points.length - 1, position + (["ArrowLeft", "ArrowDown"].includes(e.key) ? -1 : 1))));
      }}
      onChange={e => {
        const time = Number(e.target.value);
        select(points.reduce((best, item, i) => Math.abs(item.time - time) < Math.abs(points[best].time - time) ? i : best, 0));
      }} />}
    <p>Monthly median depth below ground. Lower points mean deeper water. Gaps mark missing or excluded months. The mix of sites can change.</p>
    <button className={styles.download} onClick={save}><IconDownload /> Download {points.length} months · CSV</button>
  </>;
}
