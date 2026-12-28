"use client";

import { useState } from "react";
import styles from "./ForecastResults.module.css";

export type Result = { label: string; parent?: string; n: number; months: number; error: number | null; base: number | null; hits: number; misses: number };
type Views = Record<string, Result[]>;

export function ForecastResults({ views }: { views: Views }) {
  const [view, setView] = useState("District");
  const [area, setArea] = useState(0);
  const [place, setPlace] = useState(0);
  const district = views.District[area]?.label;
  const rows = view === "Mandal" ? views.Mandal.filter(row => row.parent === district) : views[view];
  const row = rows[view === "District" ? area : place];
  const chooseDistrict = <label>District
    <select value={area} onChange={event => { setArea(Number(event.target.value)); setPlace(0); }}>
      {views.District.map((r, i) => <option key={i} value={i}>{r.label}</option>)}
    </select>
  </label>;
  return <div className={styles.results} data-testid="forecast-results">
    <h3>Check published forecasts</h3>
    <div className={styles.filters}>
      <label>Group by
        <select value={view} onChange={event => { setView(event.target.value); setPlace(0); }}>
          {Object.keys(views).map(k => <option key={k}>{k}</option>)}
        </select>
      </label>
      {(view === "District" || view === "Mandal") && chooseDistrict}
      {view !== "District" && <label>{view}
        <select value={place} onChange={event => setPlace(Number(event.target.value))}>
          {rows.map((r, i) => <option key={i} value={i}>{r.label}</option>)}
        </select>
      </label>}
    </div>
    <div aria-live="polite">
      {row && row.error != null ? <>
        <div className={styles.metrics}>
          <span>Average error <b>{row.error.toFixed(2)} m</b></span>
          <span>No change <b>{row.base == null ? "—" : row.base.toFixed(2) + " m"}</b></span>
          <span>Within 2 m <b>{row.hits} of {row.n}</b></span>
          <span>Over 5 m off <b>{row.misses} of {row.n}</b></span>
        </div>
        <p>{row.n === 1 ? "One comparison only. It cannot establish local accuracy." :
          `${row.n} comparisons across ${row.months} target ${row.months === 1 ? "month" : "months"}. ${row.months < 12 ? "Too few months to judge year-round accuracy." : ""}`}
          {view === "Model version" && " Each version is scored on its own first issue. They may cover different months or overlap."}
          {view === "Lead time" && " Lead time runs from issue to the first day of the target month."}</p>
      </> : <p>No comparable measurements here yet.</p>}
    </div>
  </div>;
}
