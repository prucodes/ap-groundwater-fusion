import sensorsJson from "../data/gw_sensors.json";
import historyJson from "../data/gw_sensors_history.json";

/* The State's automatic water-level sensors, as fetch_apwrims_sensors.py reads
   them each day: every station's latest level beside the same station a year ago.
   Server code only (about 160 KB). */

export type SensorStation = [name: string, lat: number, lng: number, district: string, mandal: string, levelM: number,
  yearAgoM: number | null, hours: number | null, boundary: number | null];

export type Sensors = {
  fetchedAt: string; latestReading: string; source: string; url: string; activeHours: number;
  state: { stations: number; active: number; medianM: number; medianYearAgoM: number; deeperThanYearAgo: number;
    shallowerThanYearAgo: number; compared: number; mandalsReporting: number; mandalsDeeperThanYearAgo: number };
  quality: { received: number; held: number; stale: number; review: number; reasons: Record<string, number>;
    heldReasons: Record<string, number>; reviews: Array<{ station: number; reasons: string[] }> };
  mandals: Array<[boundary: number, stations: number, levelM: number, yearAgoM: number | null]>;
  stations: SensorStation[];
};

export const sensors = sensorsJson as unknown as Sensors;
const checks: Record<string, string> = {
  zero_depth: "depth recorded as zero", flat_week: "unchanged for seven daily snapshots",
  abrupt_change: "unusually large daily change", prior_spike: "previous jump reversed",
  invalid_year_reference: "year comparison unavailable", large_annual_change: "over 15 m of change in a year",
};
export const sensorFlags = new Map(sensors.quality.reviews.map(({ station, reasons }) =>
  [sensors.stations[station], reasons.map(code => checks[code] ?? code).join(", ")] as const));
export const sensorHistory = historyJson as unknown as { days: Array<[string, number, number, number, number, number]> };

/** A short summary the client cockpit can carry. */
export function sensorSummary() {
  const s = sensors.state;
  return {
    latest: sensors.latestReading, active: s.active, stations: s.stations, medianM: s.medianM, yearAgoM: s.medianYearAgoM,
    deeperPct: Math.round((100 * s.deeperThanYearAgo) / Math.max(s.compared, 1)),
  };
}

/** Use the same ranked sample in the film and This Week. */
export const maxRankedDepth = 100;
export function largestFalls(live: SensorStation[], limit: number) {
  const fall = (st: SensorStation) => st[5] - (st[6] ?? st[5]);
  return live.filter(st => !sensorFlags.has(st) && st[5] <= maxRankedDepth && Math.round(fall(st) * 100) > 10)
    .sort((a, b) => fall(b) - fall(a))
    .filter((st, i, all) => all.findIndex(other => other[4] === st[4] && other[3] === st[3]) === i)
    .slice(0, limit);
}
