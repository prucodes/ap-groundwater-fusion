const MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026.04" -> "Apr 2026"; "2026-04" -> "Apr 2026"; "2025" -> "2025"; passthrough. */
export function formatPeriod(period: string | null | undefined): string {
  if (!period) return "";
  const m = String(period).match(/^(\d{4})[.\-](\d{1,2})$/);
  if (m) {
    const idx = Number(m[2]) - 1;
    return idx >= 0 && idx < 12 ? `${MONTH_ABBR[idx]} ${m[1]}` : period;
  }
  return String(period);
}
