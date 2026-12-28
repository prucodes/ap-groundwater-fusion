import Link from "next/link";
import data from "../data/nwdp_detail.json";
import { footprint, nwdp, nwdpFor } from "../lib/nwdp";
import { WellHistory } from "./WellHistory";
import styles from "./MandalArchive.module.css";

// Server only. Send the local diagram and monthly aggregates for this page alone.
const detail: Record<string, { csv: string; outline: string; command: string; network: string }> = data;

export function MandalArchive({ id }: { id: string }) {
  const info = nwdpFor(id), row = detail[id];
  if (!info || !row) return null;
  const share = footprint(info.commandPct);
  const wells = nwdp.sources["monthly.csv"], canals = nwdp.sources["canal.zip"], commands = nwdp.sources["cwc.zip"];
  return <details className={`card foldMore ${styles.fold}`} id="wells-and-canals">
    <summary><span>Well history &amp; irrigation map</span><span>{info.months ? info.months + " recorded months" : "No matched history"} · {info.canals ? "Canals mapped" : "No canal mapped"}</span></summary>
    <div className={styles.grid}>
      <section>
        <h3>Archived groundwater</h3>
        {row.csv ? <WellHistory csv={row.csv} id={id} source={wells.catalogue} /> :
          <p>No readings passed the location and quality checks here. This gap says nothing about the depth of groundwater.</p>}
      </section>
      <section>
        <h3>Irrigation projects</h3>
        <div className={styles.value}>{info.commandPct ? share + " of this outline in mapped command areas" : "No command area mapped"}</div>
        <svg viewBox="0 0 280 190" className={styles.map} role="img" aria-label={`Mandal outline. Command area overlap · ${share}. ${info.canals ? "Canal routes mapped." : "No canal route mapped."}`}>
          <path d={row.outline} fill="var(--muted)" fillOpacity=".07" fillRule="evenodd" />
          <path d={row.command} fill="#4ab99b" fillOpacity=".42" fillRule="evenodd" />
          <path d={row.network} fill="none" stroke="var(--sig-surface)" strokeWidth="1.6" strokeLinecap="round" />
          <path d={row.outline} fill="none" stroke="var(--ink-soft)" strokeWidth="1.2" />
        </svg>
        <div className={styles.key}><span>Command area</span><span>{info.canals ? "Canal" : "No canal mapped"}</span></div>
        <p>A command area is land a project aims to serve. Maps include ongoing projects. Actual irrigated area and field deliveries remain unknown.</p>
      </section>
    </div>
    <p className={styles.foot}>National Water Data Portal · <a href={wells.catalogue}>AP Ground Water Department</a> · Central Water Commission <a href={canals.catalogue}>canals</a> and <a href={commands.catalogue}>command areas</a> ({commands.published}). Approximate outlines. These layers stay separate from forecasts. <Link href="/methodology/#archive-check">See validation</Link></p>
  </details>;
}
