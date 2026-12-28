import Link from "next/link";
import { formatNumber, formatPeriod } from "../lib/data";
import { reliabilityFor } from "../lib/forecastReliability";
import type { MandalGroundwaterView } from "../lib/types";
import styles from "./MandalLevels.module.css";

const metres = (value: number | null | undefined) => value == null ? "Unavailable" : formatNumber(value, " m");

export function MandalLevels({ mandal: m }: { mandal: MandalGroundwaterView }) {
  const measured = m.display_basis === "measured" ? m.display_mbgl : null;
  const estimate = m.estimate_mbgl;
  const gap = m.obs_model_gap_m;
  const outlook = m.forecast_mbgl;
  const trust = outlook != null ? reliabilityFor(m.id, measured) : null;
  const caution = trust && trust.tone !== "good" ? trust.headline : null;
  return (
    <div className={styles.panel} data-testid="mandal-levels">
      <dl className={styles.levels}>
        <div>
          <dt>Monthly reading {m.latest_observation_period && <time>{formatPeriod(m.latest_observation_period)}</time>}</dt>
          <dd>{metres(measured)}</dd>
          <dd>{measured == null ? "No monthly record" : "Mandal depth below ground"}</dd>
        </div>
        <div>
          <dt>Model estimate {m.estimate_period && <time>{formatPeriod(m.estimate_period)}</time>}</dt>
          <dd>{metres(estimate)}</dd>
          <dd>{gap == null ? estimate == null ? "No eligible estimate" : "Different months" :
            gap === 0 ? "Matches the reading" : metres(gap) + (estimate! > measured! ? " deeper" : " shallower")}</dd>
        </div>
        <div>
          <dt>Outlook {m.forecast_target_period && <time>{formatPeriod(m.forecast_target_period)}</time>}</dt>
          <dd>{m.forecast_withheld ? "Withheld" : metres(outlook)}</dd>
          <dd>{m.forecast_withheld ? "Limited accuracy at depth" :
            outlook == null ? "No released forecast" :
            m.forecast_band_p10 != null && m.forecast_band_p90 != null ?
              <>Model range {formatNumber(m.forecast_band_p10)}–{metres(m.forecast_band_p90)}</> : "Model projection"}</dd>
        </div>
      </dl>
      <div className={styles.guide}>
        <span>{m.depth_review_period ? <>The {formatPeriod(m.depth_review_period)} reading needs review. The history ends at the last accepted reading.</> :
          m.obs_outside_band && m.estimate_band_p10 != null && m.estimate_band_p90 != null ?
            <>The {formatPeriod(m.estimate_period)} reading falls outside its estimated range of {formatNumber(m.estimate_band_p10)}–{metres(m.estimate_band_p90)}. Check local wells.</> :
          caution || "A larger depth means a lower water level."}</span>
        <Link href="/methodology/#track-record" prefetch={false}>How accurate are the estimates? →</Link>
      </div>
    </div>
  );
}
