import ledger from "../data/forecast_ledger.json";
import { formatNumber, groundwaterRecords, titleCase } from "../lib/data";
import monitor from "../data/forecast_monitor.json";
import { ForecastResults, type Result } from "./ForecastResults";
import { IconActivity } from "./icons";

/* The forecasts the site actually published, frozen the week they went out and
 * scored when their month is measured (build_forecast_ledger.py). Unlike the
 * backtest, nothing here can be revised after the outcome is known. A verdict is
 * only stated once enough forecasts have been scored to mean something. */

type Block = { forecasts: number; maeM: number; biasM: number; bandCoveragePct: number | null;
  pairedForecasts?: number; pairedMaeM?: number; noChangeMaeM?: number; gainPct?: number | null;
  withinOneMetre: number; withinTwoMetres: number; overFiveMetres: number; byModel: Record<string, number>;
  origin?: string; expectedChangeM?: number | null; measuredChangeM?: number | null; yearAgoMinusMeasuredM?: number | null } | null;
/** The next month with enough forecasts to judge, read against the latest reading since their origin. */
type NextTest = { target: string; forecasts: number; issued: string | null; origin: string | null; latestMonth: string | null;
  expectedChangeM: number | null; soFarChangeM: number | null; yearAgoMinusLatestM: number | null } | null;
type Ledger = { weeksFrozen: number; firstIssued: string | null; lastIssued: string | null; forecastsTracked: number;
  latestModel: string | null; byVersion: Record<string, { scored: Block; byTarget: Record<string, Block>; pendingByTarget: Record<string, number> }>; byOriginDepth: Record<string, Block>;
  excluded: { unmatchedSource: number; lateOnly: number };
  scored: Block; byTarget: Record<string, NonNullable<Block>>; pendingByTarget: Record<string, number>; nextTest?: NextTest };

const MIN_TO_JUDGE = 100;
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const monthName = (period: string) => `${MONTHS[Number(period.slice(5, 7)) - 1]} ${period.slice(0, 4)}`;
const month = (period: string) => MONTHS[Number(period.slice(5, 7)) - 1];
/** Metres below ground, so negative is the water table rising. */
const moved = (m: number) => Math.abs(m) < 0.05 ? "about where it was" : `${Math.abs(m).toFixed(1)} m ${m < 0 ? "nearer the surface" : "deeper"}`;
/* Each forecast leans partly on the same month a year earlier (build_forecast.py). Where
   that month stood a metre or more away from this year's reading, the lean is worth saying. */
const LEAN_M = 1;
function Lean({ target, gapM, against }: { target: string; gapM: number | null | undefined; against: string }) {
  if (gapM == null || Math.abs(gapM) < LEAN_M) return null;
  return <> Each forecast also leans partly on the same month a year earlier, and last {month(target)} the water table stood {moved(gapM)} than {against}: {gapM < 0 ? "in a drier year that lean pulls a forecast too shallow" : "in a wetter year that lean pulls a forecast too deep"}.</>;
}
const day = (iso: string | null) => iso ? new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : "";

/** The fold's one-line summary on Methodology: a verdict only once there is one to give. */
export function ledgerFoldNote() {
  const scored = (ledger as unknown as Ledger).scored?.forecasts ?? 0;
  return scored >= MIN_TO_JUDGE
    ? `${scored.toLocaleString("en-IN")} published forecasts checked against readings`
    : "Frozen calls and measured outcomes; still too few to judge";
}

function localResults() {
  const scores = monitor.published;
  if (!scores.overall || scores.overall.n !== ledger.scored?.forecasts || scores.overall.mae !== ledger.scored?.maeM
      || monitor.lastMeasurement < (Object.keys(ledger.byTarget).sort().at(-1) ?? "")) return null;
  type Score = { n: number; months: number; mae: number; paired: number; baselineMae: number | null; within2: number; over5: number };
  const entry = (label: string, s: Score, parent?: string): Result => ({
    label, parent, n: s.n, months: s.months, error: s.mae, base: s.paired === s.n ? s.baselineMae : null,
    hits: s.within2, misses: s.over5,
  });
  const bySeries: Record<string, Score> = scores.series;
  const byDepth: Record<string, Score> = scores.depth;
  const places = groundwaterRecords.flatMap(({ identity: id }) => {
    const s = bySeries[id.joinedSourceSeriesIds[0]];
    return id.joinedSourceSeriesIds.length === 1 && s ? [entry(titleCase(id.mandalName), s, titleCase(id.districtName))] : [];
  }).sort((a, b) => a.label.localeCompare(b.label));
  const bands = { under5: "Under 5 m", "5to10": "5 to under 10 m", "10to20": "10 to under 20 m", "20plus": "20 m or deeper", unknown: "Depth unknown" };
  return <ForecastResults views={{
    District: Object.entries(scores.district).map(([k, s]) => entry(titleCase(k), s)),
    Mandal: places,
    "Starting depth": Object.entries(bands).flatMap(([k, label]) => byDepth[k] ? [entry(label, byDepth[k])] : []),
    "Target season": Object.entries(scores.season).map(([k, s]) => entry(k, s)),
    "Lead time": Object.entries(scores.lead).map(([k, s]) => entry(k, s)),
    "Model version": Object.entries((ledger as unknown as Ledger).byVersion).map(([key, v]) => {
      const s = v.scored;
      return { label: key.replace(/^phase0-forecast-3m-/, "v"), n: s?.forecasts ?? 0,
        months: Object.keys(v.byTarget).length, error: s?.maeM ?? null,
        base: s && s.pairedForecasts === s.forecasts ? s.noChangeMaeM ?? null : null,
        hits: s?.withinTwoMetres ?? 0, misses: s?.overFiveMetres ?? 0 };
    }),
  }} />;
}

export function ForecastLedger() {
  const data = ledger as unknown as Ledger;
  if (!data.forecastsTracked) return null;
  const scored = data.scored;
  const judged = scored !== null && scored.forecasts >= MIN_TO_JUDGE;
  const version = data.latestModel ? data.byVersion[data.latestModel] : null;
  const current = version?.scored;
  const due = Object.entries(version?.pendingByTarget ?? {}).filter(([, n]) => n >= MIN_TO_JUDGE).map(([t]) => t).sort()[0];
  const deep = data.byOriginDepth["20plus"];
  // The earliest month with enough forecasts to judge; a few stale mandals with no
  // reading for an older month should not stand in for the next real test.
  const pending = Object.entries(data.pendingByTarget).sort((a, b) => a[0].localeCompare(b[0]));
  const next = pending.find(([, n]) => n >= MIN_TO_JUDGE) ?? pending.sort((a, b) => b[1] - a[1])[0];
  // The latest month judged on its own, for what its forecasts expected against what came.
  const lastJudged = Object.entries(data.byTarget ?? {}).filter(([, b]) => b.forecasts >= MIN_TO_JUDGE).sort((a, b) => b[0].localeCompare(a[0]))[0];
  const test = data.nextTest;
  return (
    <section className="card" id="forecast-ledger" aria-labelledby="forecast-ledger-title" data-testid="forecast-ledger">
      <div className="cardHead">
        <div className="cardTitle" id="forecast-ledger-title"><span className="titleIcon"><IconActivity /></span>The forecast track record</div>
      </div>
      <p className="cardLede">
        <strong>{current
          ? `Scored separately, the current version averaged ${formatNumber(current.maeM)} m error over ${current.forecasts.toLocaleString("en-IN")} forecasts.`
          : "The current version has no scored forecasts yet."}</strong>
        {!current && due ? ` Its first large test is for ${monthName(due)}.` : null}
        {" "}The three months start at the last measurement. Publication can come later.
      </p>
      <div className="monsoonHeadline">
        <div className="monsoonStat"><span>Forecasts on record</span><strong>{data.forecastsTracked.toLocaleString("en-IN")}</strong><em>since {day(data.firstIssued)}</em></div>
        {judged ? (
          <>
            <div className="monsoonStat"><span>Average error</span><strong>{formatNumber(scored!.maeM)} m</strong><em>{scored!.forecasts.toLocaleString("en-IN")} forecasts scored</em></div>
            {scored!.noChangeMaeM != null ? <div className="monsoonStat"><span>No change</span><strong>{formatNumber(scored!.noChangeMaeM)} m</strong><em>{scored!.gainPct != null && scored!.gainPct >= 0 ? `model error ${formatNumber(scored!.gainPct)}% lower` : `model error ${formatNumber(Math.abs(scored!.gainPct ?? 0))}% higher`}</em></div> : null}
            {scored!.bandCoveragePct != null ? <div className="monsoonStat"><span>In the 80% range</span><strong>{formatNumber(scored!.bandCoveragePct)}%</strong><em>of measured outcomes</em></div> : null}
          </>
        ) : (
          <div className="monsoonStat"><span>Scored so far</span><strong>{scored ? scored.forecasts : 0}</strong><em>too few to judge; a verdict needs {MIN_TO_JUDGE} or more</em></div>
        )}
      </div>
      {scored && judged ? (
        <p className="cardNote" data-testid="forecast-accuracy">
          {scored.withinOneMetre} of {scored.forecasts} forecasts were within 1 m, {scored.withinTwoMetres} within 2 m and {scored.overFiveMetres} missed by more than 5 m.
          {deep?.pairedMaeM != null && deep.noChangeMaeM != null ? <> For the {deep.pairedForecasts} starting at 20 m or deeper, average error was <strong>{deep.pairedMaeM.toFixed(2)} m</strong> against {deep.noChangeMaeM.toFixed(2)} m for no change.</> : null}
        </p>
      ) : null}
      {judged && lastJudged && lastJudged[1].origin && lastJudged[1].expectedChangeM != null && lastJudged[1].measuredChangeM != null ? (
        <p className="cardNote" data-testid="forecast-ledger-expected">
          {lastJudged[1].forecasts.toLocaleString("en-IN")} forecasts were for {monthName(lastJudged[0])}. From {month(lastJudged[1].origin)}, the median forecast was {moved(lastJudged[1].expectedChangeM)}.
          The measured change was {moved(lastJudged[1].measuredChangeM)}.
        </p>
      ) : !judged && test && test.origin && test.issued && test.expectedChangeM != null ? (
        <p className="cardNote" data-testid="forecast-ledger-next">
          The {test.forecasts.toLocaleString("en-IN")} forecasts for {monthName(test.target)} were frozen on {day(test.issued)} from {month(test.origin)}&rsquo;s
          readings. They expect the median mandal&rsquo;s water table {moved(test.expectedChangeM)} than in {month(test.origin)}
          {test.latestMonth && test.soFarChangeM != null ? <>; {month(test.latestMonth)}&rsquo;s readings had it {moved(test.soFarChangeM)}</> : null}.
          {test.latestMonth ? <Lean target={test.target} gapM={test.yearAgoMinusLatestM} against={`in ${month(test.latestMonth)} this year`} /> : null}
        </p>
      ) : null}
      {next ? <p className="cardNote"><strong>Next to be scored</strong> · {next[1].toLocaleString("en-IN")} forecasts for {monthName(next[0])}.</p> : null}
      <p className="cardNote">
        We score each series&rsquo; first forecast before the target month against the measured depth and compare it with repeating the last reading.
        We excluded {data.excluded.lateOnly} late entries and {data.excluded.unmatchedSource} unmatched series.
        Each weekly file has a SHA-256 fingerprint. Last archived {day(data.lastIssued)}.
      </p>
      {localResults()}
    </section>
  );
}
