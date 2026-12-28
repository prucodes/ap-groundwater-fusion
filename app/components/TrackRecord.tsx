import Link from "next/link";
import { formatPeriod, latestObservationPeriod, mandals, observationSeries } from "../lib/data";
import { monthlyCheck } from "../lib/monthlyCheck";
import { trackRecord, type TrackVerdict } from "../lib/trackRecord";
import styles from "./TrackRecord.module.css";

/* Every part of the site, by the calls it makes and how often they came true
   (lib/trackRecord.ts). Pair the latest monthly values on the server. */

export const VERDICT_WORDS: Record<TrackVerdict, string> = {
  holds: "Holds up",
  mixed: "Holds, with a limit",
  "not yet": "Not borne out yet",
  pending: "Being tested",
};

export function TrackRecord() {
  const rows = trackRecord();
  const check = monthlyCheck(latestObservationPeriod, mandals, observationSeries);
  return (
    <section className="card" id="track-record" aria-labelledby="track-record-title" data-testid="track-record">
      <div className="cardHead">
        <h2 className="cardTitle" id="track-record-title">Track record</h2>
        <span className="cardSub">Open a result for the evidence</span>
      </div>
      <p className="cardLede">
        {check ? <span data-testid="latest-month-check">
          In <b>{formatPeriod(check.period)}</b>, estimates were within 1 m of the monthly reading in <b>{check.close} of {check.count} mandals</b>. This checks the same month. Forecasts are scored separately.
        </span> : "The monthly estimate and the forecast are tested separately. Forecasts are checked when later readings arrive."}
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
                {e.id === "nowcast" && check && <div className={styles.paired} data-testid="monthly-comparison">
                  <p><b>{formatPeriod(check.period)}</b> · Average absolute error was <b>{check.mae.toFixed(2)} m</b>. Keeping the {formatPeriod(check.prior)} reading for the same mandals gave <b>{check.carryMae.toFixed(2)} m</b>.
                    {check.deepMae !== null && <> For the {check.deep} mandals starting at 20 m or deeper, model error averaged <b>{check.deepMae.toFixed(2)} m</b>.</>}</p>
                  <small>Only mandals with both monthly readings and a matching estimate qualify. Readings under review are excluded. A mandal average can differ from a single well.</small>
                </div>}
                <p>{e.headline}</p>
                <small>{e.detail}</small>
                {e.href.startsWith("/methodology/#")
                  ? <a href={e.href.slice("/methodology/".length)}>View forecast record →</a>
                  : <Link href={e.href} prefetch={false}>{e.id === "sensors" ? "See daily sensors" : `Explore ${e.product.toLowerCase()}`} →</Link>}
              </div>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}
