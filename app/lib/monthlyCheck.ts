// Same-month reconstruction only. Never interpret a recently rebuilt estimate
// as a forecast issued before the observations arrived.
import type { MandalGroundwaterView } from "./types";

type Row = Pick<MandalGroundwaterView, "id" | "display_basis" | "display_mbgl" | "depth_review_period" |
  "estimate_mbgl" | "estimate_period" | "latest_observation_period">;
type Archive = Record<string, { observations: { period: string; value: number }[] }>;

export function monthlyCheck(period: string, rows: Row[], archive: Archive) {
  if (!/^\d{4}-(0[1-9]|1[012])$/.test(period)) return null;
  const [year, month] = period.split("-").map(Number);
  const prior = new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 7);
  let count = 0, total = 0, carry = 0, close = 0, deep = 0, deepError = 0;
  for (const row of rows) {
    if (row.display_basis !== "measured" || row.depth_review_period ||
        row.latest_observation_period !== period || row.estimate_period !== period) continue;
    const measured = row.display_mbgl, estimate = row.estimate_mbgl;
    const previous = archive[row.id]?.observations.filter(o => o.period === prior);
    if (previous?.length !== 1 || measured == null || estimate == null ||
        ![measured, estimate, previous[0].value].every(Number.isFinite)) continue;
    // Displayed depth and estimate are published to centimetres, history to millimetres.
    const error = Math.abs(Math.round(measured * 100) - Math.round(estimate * 100));
    total += error;
    carry += Math.abs(measured - previous[0].value);
    if (error <= 100) close++;
    if (previous[0].value >= 20) {
      deep++;
      deepError += error;
    }
    count++;
  }
  return count ? {
    count, period, prior, close, mae: total / (100 * count), carryMae: carry / count,
    deep, deepMae: deep ? deepError / (100 * deep) : null,
  } : null;
}
