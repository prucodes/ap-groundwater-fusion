import Link from "next/link";
import { trackRecord, type TrackVerdict } from "../lib/trackRecord";
import styles from "./TrackRecord.module.css";

/* Every part of the site, by the calls it makes and how often they came true
   (lib/trackRecord.ts). Server rendered; each figure is read from its own test's file. */

export const VERDICT_WORDS: Record<TrackVerdict, string> = {
  holds: "Holds up",
  mixed: "Holds, with a limit",
  "not yet": "Not borne out yet",
  pending: "Being tested",
};

export function TrackRecord() {
  const rows = trackRecord();
  return (
    <section className="card" id="track-record" aria-labelledby="track-record-title" data-testid="track-record">
      <div className="cardHead">
        <h2 className="cardTitle" id="track-record-title">Track record</h2>
        <span className="cardSub">Open a result for the evidence</span>
      </div>
      <p className="cardLede">
        Historical tests use earlier observations. Published forecasts are checked against readings that came in later.
      </p>
      <ol className={styles.list}>
        {rows.map(e => (
          <li key={e.id} data-verdict={e.verdict} data-testid={`track-${e.id}`}>
            <details>
              <summary className={styles.head}>
                <strong>{e.product}</strong><em>{e.kind}</em>
                <span className={styles.badge}>{VERDICT_WORDS[e.verdict]}</span>
              </summary>
              <div className={styles.body}>
                <p>{e.headline}</p>
                <small>{e.detail}</small>
                {e.href.startsWith("/methodology/#")
                  ? <a href={e.href.slice("/methodology/".length)}>View forecast record →</a>
                  : <Link href={e.href} prefetch={false}>Explore {e.product.toLowerCase()} →</Link>}
              </div>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}
