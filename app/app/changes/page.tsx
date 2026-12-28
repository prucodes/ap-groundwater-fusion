import type { Metadata } from "next";
import Link from "next/link";
import { PageBriefList } from "../../components/PageBrief";
import { IconArrowRight, IconCalendar, IconFile, IconPlay, IconTarget } from "../../components/icons";
import { asOf, changes, delta, format, sortedItems, type Item, type Mover } from "../../lib/weeklyChanges";
import { CATEGORY_CODE, CATEGORY_META, place, shortDate } from "../../lib/drought";
import { droughtWatch } from "../../lib/droughtWatch";
import { STATIC_MAP_VIEW } from "../../lib/staticMap";
import { WeekMoveMap } from "../../components/WeekMoveMap";
import { GEC_CATEGORIES, type GecCategory } from "../../lib/agriculture";
import { fieldPriority, PRIORITY_SIGNALS, standsOut } from "../../lib/fieldPriority";
import { fieldSignals } from "../../lib/fieldSignalsServer";
import styles from "./Changes.module.css";
import { RowFold, foldAt } from "../../components/RowFold";
import { brief } from "../../lib/pageBriefs";
import { sensors } from "../../lib/sensors";
import { SensorPulse } from "../../components/SensorPulse";

export const metadata: Metadata = {
  title: "This Week | AP Water Intelligence",
  description: "Changes since each source’s previous published snapshot: gauge rain, soil moisture, reservoirs, drought-manual triggers, groundwater status and NOAA's El Niño outlook, each with its own date.",
};

const DIRECTION_TEXT: Record<string, string> = { better: "Better", worse: "Worse", same: "No change", moved: "Moved", revised: "Revised, same reading period" };
const STATUS_TEXT: Record<string, string> = { stable: "Stable", watch: "Watch", stress: "Stress" };

function categoryLabel(key: string) {
  return (CATEGORY_META as Record<string, { label: string }>)[key]?.label ?? key;
}

/** Last week's and this week's manual reading for every mandal on the map, and which way the
 *  listed ones moved, each as one character per boundary index for the client map. */
function weekMoves() {
  const count = droughtWatch.mandals.reduce((n, row) => Math.max(n, row.i + 1), 0);
  const before = Array<string>(count).fill(CATEGORY_CODE.insufficient), after = [...before], moves = Array<string>(count).fill("n");
  for (const row of droughtWatch.mandals) {
    before[row.i] = CATEGORY_CODE[row.prev] ?? CATEGORY_CODE.insufficient;
    after[row.i] = CATEGORY_CODE[row.category] ?? CATEGORY_CODE.insufficient;
  }
  changes.drought.worse.forEach(m => { if (m.i !== undefined && m.i < count) moves[m.i] = "w"; });
  changes.drought.better.forEach(m => { if (m.i !== undefined && m.i < count) moves[m.i] = "b"; });
  return { before: before.join(""), after: after.join(""), moves: moves.join("") };
}

/** Where a group of movers sits: the districts holding three or more of them, or how thinly they spread. */
function spread(movers: Mover[], noun: string) {
  const byDistrict = new Map<string, number>();
  movers.forEach(m => byDistrict.set(m.d ?? "", (byDistrict.get(m.d ?? "") ?? 0) + 1));
  const ranked = [...byDistrict].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const lead = ranked.filter(([, n]) => n >= 3).slice(0, 3);
  if (lead.length) {
    const names = lead.map(([d, n]) => `${place(d)} (${n})`);
    return `${noun} gather in ${names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0]}`;
  }
  return `${noun} are spread over ${ranked.length} districts, no more than ${ranked[0]?.[1] ?? 0} in any one`;
}

/** The map's finding in a sentence: how many moved into severe, and where the worse and better readings sit. */
function moveStory() {
  const { worse, better } = changes.drought;
  const severe = worse.filter(m => m.to === "severe").length;
  const parts = [
    worse.length ? spread(worse, "Worse readings") : null,
    better.length ? spread(better, worse.length ? "better ones" : "Better readings") : null,
  ].filter(Boolean);
  return `${severe ? `${severe} moved into severe. ` : ""}${parts.join("; ")}.`;
}

export default function ChangesPage() {
  const items = changes.items;
  const first = items.every(item => item.before === null);
  const priorityCount = fieldPriority().rows.filter(r => r.lit >= 4).length;
  // Moved figures lead, worse first; the ones that held steady follow as a slim row.
  const sorted = sortedItems();
  const moved = sorted.filter(item => item.direction !== "same");
  const steady = sorted.filter(item => item.direction === "same");
  const droughtMoves = [...changes.drought.worse.map(m => ({ ...m, worse: true })), ...changes.drought.better.map(m => ({ ...m, worse: false }))];

  return (
    <div className={`pageWrap ${styles.page}`}>
      <header className={styles.masthead}>
        <div>
          <span className={styles.kicker}>Andhra Pradesh / Weekly water briefing · Prototype</span>
          <h1>This Week<span className={styles.issueDate}><IconCalendar />{shortDate(changes.generatedAt, true)}</span></h1>
        </div>
        <div className={styles.mastheadLinks}>
          <Link href="/weekly-film/" className={styles.digestLink} data-testid="film-link"><IconPlay />Watch in a minute<IconArrowRight /></Link>
          <Link href="/digest/" className={styles.digestLink} data-testid="digest-link"><IconFile />One-page digest<IconArrowRight /></Link>
        </div>
      </header>
      <div className={styles.brief}>
        <PageBriefList brief={brief("/changes", first ? <>No earlier headline snapshot to compare yet; <b>{priorityCount} mandals</b> have four or more stress signals.</> : <><a href="#field-teams"><b>{priorityCount} mandals</b> show four or more signs of water stress. Open the field register →</a></>)} />
      </div>
      <nav className="jumpNav reviewNav" aria-label="Weekly sections">
        <a href="#sensors-today">Daily sensors</a>
        <a href="#weekly-comparison">Weekly changes</a>
        <a href="#week-moves-title">Drought map</a>
        <a href="#field-teams">Field register</a>
      </nav>
      <section className={styles.today} id="sensors-today" aria-labelledby="sensors-today-title">
        <h2 id="sensors-today-title">Daily groundwater <span>{shortDate(sensors.latestReading, true)}</span></h2>
        <p>Each recorder is compared with its own reading a year earlier. Deeper means the water table fell.</p>
        <SensorPulse />
      </section>
      <section id="weekly-comparison" className={styles.summary} aria-label="Week at a glance">
        <span className={styles.summaryText}>Weekly changes · {items.length} headlines <small>{changes.comparedWith.committedAt ? `Compared with ${shortDate(changes.comparedWith.committedAt, true)}` : changes.comparedWith.label}</small></span>
        <ul className={styles.tally} aria-label="Headline comparison counts">
          <li data-tone="worse"><b>{changes.counts.worse}</b>worse</li>
          <li data-tone="better"><b>{changes.counts.better}</b>better</li>
          {changes.counts.moved ? <li data-tone="moved"><b>{changes.counts.moved}</b>context only</li> : null}
          {changes.counts.revised ? <li data-tone="same"><b>{changes.counts.revised}</b>revised</li> : null}
          <li data-tone="same"><b>{changes.counts.same}</b>unchanged</li>
          {changes.counts.unknown ? <li data-tone="unknown"><b>{changes.counts.unknown}</b>unpaired</li> : null}
        </ul>
        {steady.length ? <a href="#weekly-register" className={styles.registerLink}>Source register <IconArrowRight /></a> : null}
      </section>
      <section className={styles.headlines} aria-label="Headlines this week" data-testid="weekly-changes">
      <div className={styles.briefingGrid}>
        <div className={styles.leadColumn}>
        {moved.length ? (
          <>
            <h2 className={styles.groupHead}>01 / Changes in this briefing <span>{moved.length} headline{moved.length === 1 ? "" : "s"}</span></h2>
            <div className={styles.cards}>
              {moved.map((item, order) => <ChangeCard item={item} key={item.key} order={order} />)}
            </div>
          </>
        ) : <p className={styles.empty}>No headline changed in this comparison. A retained figure is not evidence that conditions are safe.</p>}
          {priorityCount > 0 ? <a href="#field-teams" className={styles.priority} data-testid="weekly-field-priority">
            <span className={styles.priorityIcon}><IconTarget /></span>
            <span><span className={styles.kicker}>Next / Verify in the field</span><strong>{priorityCount}<small>mandals with 4+ stress signals</small></strong><span>Overlapping signals, not independent confirmations. Start with a verification visit.</span></span>
            <IconArrowRight />
          </a> : null}
          <p className={styles.scopeNote}>Prototype briefing. Dated source readings and derived screening, not live telemetry or a drought declaration.</p>
        </div>
      <section className={styles.moves} aria-labelledby="week-moves-title" data-testid="week-moves">
        <header className={styles.movesHead}>
          <span className={styles.kicker}>02 / Where it moved</span>
          <h2 id="week-moves-title">{droughtMoves.length
            ? <>{changes.drought.worse.length} mandals read worse on the drought manual this week, {changes.drought.better.length} better</>
            : <>No mandal changed its drought manual reading this week</>}</h2>
          {droughtMoves.length ? <p>{moveStory()}</p> : null}
          <p className={styles.basis}>Mandal comparison: one week of rain earlier. Separate from the headline refresh above.</p>
        </header>
        <div className={styles.movesGrid}>
          <div className={styles.movesMain}>
          <WeekMoveMap {...weekMoves()} aspect={STATIC_MAP_VIEW.width / STATIC_MAP_VIEW.height}
            label={`Drought manual reading by mandal: ${changes.drought.worse.length} worse and ${changes.drought.better.length} better than last week.`} />
          <details className={styles.movesList}>
            <summary>Readings that moved <b>{droughtMoves.length} mandals</b><span>View register</span></summary>
            <div className={styles.listHead}>
              <h3>Readings that moved</h3>
              <span>{changes.drought.basis.charAt(0).toUpperCase() + changes.drought.basis.slice(1)}</span>
            </div>
            {droughtMoves.length ? (
              <RowFold id="moved-drought-rows" total={droughtMoves.length} visible={8} noun="mandals">
              <ul>
                {droughtMoves.map((m, i) => (
                  <li key={m.i ?? `${m.d}-${m.m}`} data-worse={m.worse} {...foldAt(i, 8)}>
                    <span className={styles.mark}>{m.worse ? "▲" : "▼"}</span>
                    <span className={styles.where}><b>{place(m.m ?? "")}</b><small>{place(m.d ?? "")}</small></span>
                    <span className={styles.move}>{categoryLabel(m.from)} → <b>{categoryLabel(m.to)}</b></span>
                  </li>
                ))}
              </ul>
              </RowFold>
            ) : <p className={styles.empty}>No mandal changed its reading this week.</p>}
            <Link href="/drought" className={styles.more}>Open the Drought Watch →</Link>
          </details>
          </div>
          <section className={styles.list} aria-label="Groundwater status that moved">
            <div className={styles.listHead}>
              <h3>Groundwater status that moved</h3>
              <span>Latest reading {asOf(changes.groundwater.latestMonth.before)} → {asOf(changes.groundwater.latestMonth.after)} · {changes.groundwater.worse} worse, {changes.groundwater.better} better</span>
            </div>
            {changes.groundwater.moved.length ? (
              <RowFold id="moved-groundwater-rows" total={changes.groundwater.moved.length} visible={8} noun="mandals">
              <ul>
                {changes.groundwater.moved.map((m, i) => (
                  <li key={m.id} data-worse={m.worse} {...foldAt(i, 8)}>
                    <span className={styles.mark}>{m.worse ? "▲" : "▼"}</span>
                    <span className={styles.where}><b>{place(m.mandal ?? "")}</b><small>{place(m.district ?? "")}</small></span>
                    <span className={styles.move}>{STATUS_TEXT[m.from] ?? m.from} → <b>{STATUS_TEXT[m.to] ?? m.to}</b></span>
                  </li>
                ))}
              </ul>
              </RowFold>
            ) : (
              <p className={styles.empty}>
                {changes.groundwater.latestMonth.before === changes.groundwater.latestMonth.after
                  ? `No new month of groundwater readings since the last refresh; the latest is still ${asOf(changes.groundwater.latestMonth.after)}. Readings arrive monthly.`
                  : "No mandal changed its groundwater status."}
              </p>
            )}
            {changes.groundwater.truncated ? <p className={styles.empty}>Showing the first {changes.groundwater.moved.length}; every mandal&rsquo;s status is on the <Link href="/map/">Mandal Map</Link>.</p> : null}
            <Link href="/changes/#field-teams" className={styles.more}>Open the field-team register →</Link>
          </section>
        </div>
      </section>
      </div>
        {steady.length ? (
          <details className={styles.steadyRegister} id="weekly-register">
            <summary><span>03 / Held steady</span><b>{steady.length} headline{steady.length === 1 ? "" : "s"}</b><span>Same figure does not mean a new reading</span></summary>
            <div className={`${styles.cards} ${styles.cardsSteady}`}>
              {steady.map(item => <ChangeCard item={item} key={item.key} />)}
            </div>
          </details>
        ) : null}
      </section>

      <FieldTeams />


      <p className={styles.foot}>
        Compared with {changes.comparedWith.label}{changes.comparedWith.commit ? ` (commit ${changes.comparedWith.commit}${changes.comparedWith.committedAt ? `, ${shortDate(changes.comparedWith.committedAt, true)}` : ""})` : ""}.{" "}
        Built each Monday by the weekly refresh, after every source has been fetched and before anything is published. A feed that failed or looked
        mid-revision keeps its previous figure, and its date above says so. Rain, soil and reservoirs: APWRIMS. Drought readings: this site&rsquo;s reading
        of the national drought manual, not a declaration. Groundwater: APWRIMS monthly series. El Niño: NOAA CPC.
      </p>
    </div>
  );
}

/** One headline: its figure now, which way it moved, what it was, and the dates of both readings. */
function ChangeCard({ item, order }: { item: Item; order?: number }) {
  const comparable = item.before !== null && item.after !== null && Number.isFinite(item.before) && Number.isFinite(item.after) && item.direction !== "same";
  const change = delta(item);
  // One figure, its change beside it, and where it came from in a single quiet line; the whole card is the link.
  return (
    <Link href={item.href} className={styles.card} data-direction={item.direction ?? "new"} data-key={item.key} data-rise={order === undefined ? undefined : ""} style={order === undefined ? undefined : { "--rise": order } as React.CSSProperties}>
      <span className={styles.cardLabel}>{item.label}</span>
      <span className={styles.valueRow}>
        <strong className={styles.value}>{format(item.after, item.unit)}</strong>
        <span className={styles.badge}>
          {change && item.direction !== "same" ? <b>{change}</b> : null}
          {item.direction ? DIRECTION_TEXT[item.direction] : item.after === null ? "No current reading" : "First reading"}
        </span>
      </span>
      {comparable
        ? <span className={styles.was} data-testid="weekly-comparison" role="img"
            aria-label={`Previous ${format(item.before, item.unit)}; current ${format(item.after, item.unit)}. Two snapshots, not a trend.`}>
            was {format(item.before, item.unit)} · {item.beforeAsOf && item.beforeAsOf !== item.afterAsOf ? `${asOf(item.beforeAsOf)} → ${asOf(item.afterAsOf)}` : `as of ${asOf(item.afterAsOf)}`}
          </span>
        : <span className={styles.was}>
            {item.beforeAsOf && item.beforeAsOf !== item.afterAsOf ? `${asOf(item.beforeAsOf)} → ${asOf(item.afterAsOf)}` : `As of ${asOf(item.afterAsOf)}`}
          </span>}
      {item.refreshed === false ? <span className={styles.note}>Observation period unchanged; any value change is a revision.</span> : null}
      {item.note ? <span className={styles.note}>{item.note}</span> : null}
      <IconArrowRight className={styles.cardArrow} aria-hidden="true" />
    </Link>
  );
}

/** Where several published signals point the same way: a list for field verification visits. */
function FieldTeams() {
  const { rows, soilAsOf, window } = fieldPriority();
  // Every mandal the count above names: eight show first and the rest open in place.
  const shown = rows.filter(row => row.lit >= 4);
  const tally = [6, 5, 4].map(n => ({ n, count: rows.filter(row => row.lit === n).length }));
  const veg = fieldSignals.vegetation, gw = fieldSignals.assessment;
  if (!shown.length) return (
    <section className={styles.teams} id="field-teams" aria-labelledby="field-teams-title" data-testid="field-teams">
      <h2 id="field-teams-title">Field-team register</h2>
      <p>No mandal meets the four-signal threshold in this update. Check local conditions where observations are missing.</p>
    </section>
  );
  return (
    <section className={styles.teams} id="field-teams" aria-labelledby="field-teams-title" data-testid="field-teams">
      <div className={styles.teamsHead}>
        <div>
          <span className={styles.kicker}>Where field teams would learn most this week</span>
          <h2 id="field-teams-title">Field-team register</h2>
          <p>Four or more of six signals suggest a field visit. This is not a ranking of need, an allocation or a declaration. The signals are not all independent. Rain feeds the soil moisture model, which informs the crop check.</p>
        </div>
        <ul className={styles.teamsTally} aria-label="Mandals by how many signals agree">
          {tally.map(t => <li key={t.n}><b>{t.count}</b>{t.n === 6 ? "all six" : `${t.n} of 6`}</li>)}
        </ul>
      </div>
      <RowFold id="field-team-rows" total={shown.length} visible={8} noun="mandals">
      <div className={styles.matrixWrap}>
        <table className={styles.matrix}>
          <thead>
            <tr>
              <th scope="col">Mandal</th>
              {PRIORITY_SIGNALS.map(signal => <th scope="col" key={signal.key} title={signal.label}><span>{signal.short}</span></th>)}
              <th scope="col">Agree</th>
              <th scope="col">What stands out</th>
              <th scope="col"><span className={styles.srOnly}>Field report</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((row, rank) => (
              <tr key={row.index} {...foldAt(rank, 8)}>
                <th scope="row"><span className={styles.rank}>{rank + 1}</span>{row.id ? <Link href={`/mandals/${row.id}`}>{place(row.mandal)}</Link> : place(row.mandal)}<small>{place(row.district)}</small></th>
                {PRIORITY_SIGNALS.map(signal => {
                  const value = row.signals[signal.key];
                  return <td key={signal.key} data-state={value === null ? "unknown" : value ? "yes" : "no"} aria-label={`${signal.short}: ${value === null ? "no usable value" : value ? "points to stress" : "does not"}`}><i /></td>;
                })}
                <td className={styles.agree}><b>{row.lit}</b><small>/{row.known}</small></td>
                <td className={styles.stands}>{standsOut(row)}</td>
                <td className={styles.report}><Link href={`/field-report/?m=${row.index}`} aria-label={`Write a field report for ${place(row.mandal)}`}>Report</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </RowFold>
      <ol className={styles.signalKey}>
        {PRIORITY_SIGNALS.map(signal => <li key={signal.key}><b>{signal.short}.</b> {signal.label}</li>)}
      </ol>
      <p className={styles.teamsFoot}>
        Filled: points to stress. Open: does not. Faint: no usable value. Crop water: soil moisture of {soilAsOf ? shortDate(soilAsOf, true) : "this week"} and ECMWF&rsquo;s forecast{window ? ` (${shortDate(window.slice(0, 10), true)} to ${shortDate(window.slice(-10), true)})` : ""}, the seven reference crops taken at mid-season.
        {veg ? ` Vegetation: NOAA VCI over cropland, ${shortDate(veg.averaged[0].approxStart, true)} to ${shortDate(veg.averaged[veg.averaged.length - 1].approxEnd, true)}.` : ""}
        {gw ? ` Extraction: CGWB / State GWD assessment ${gw.year}.` : ""} <Link href="/agriculture/#field-week">Check any of them crop by crop →</Link>{" "}
        <Link href="/field-report/">Teams: write and share a field report →</Link>
      </p>
    </section>
  );
}
