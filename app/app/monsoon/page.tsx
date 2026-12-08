import Link from "next/link";
import { CanalWater } from "../../components/CanalWater";
import tankFill from "../../data/tank_fill.json";
import { HeaderHero } from "../../components/HeaderHero";
import { EvidenceComparison } from "../../components/EvidenceComparison";
import {
  IconActivity,
  IconAlert,
  IconCloudRain,
  IconDroplet,
  IconGlobe,
  IconMap,
  IconShield,
  IconWaves,
} from "../../components/icons";
import { ExportMonsoonWatchButton } from "../../components/ExportButtons";
import { ElNinoChain, EnsoTrail, RainfallHistory, RechargeMap, RechargeTrajectory } from "../../components/MonsoonVisuals";
import { PacificEnso } from "../../components/PacificEnso";
import { MonsoonFilm } from "../../components/MonsoonFilm";
import { EnsoOutlook } from "../../components/monsoon/EnsoOutlook";
import { TemperatureRecord } from "../../components/TemperatureRecord";
import { WaterBanked } from "../../components/WaterBanked";
import { sensors } from "../../lib/sensors";
import { PostMonsoonWindow } from "../../components/PostMonsoonWindow";
import { GraceFilm, type GraceFilmData } from "../../components/GraceFilm";
import graceFilm from "../../data/grace_film.json";
import { RainFilm, type RainFilmData } from "../../components/RainFilm";
import rainFilm from "../../data/rain_film.json";
import { WatchEvidenceStatus } from "../../components/WatchEvidenceStatus";
import { CountedReach } from "../../components/CountedReach";
import { RowFold, foldAt } from "../../components/RowFold";
import { apTemperature, formatNumber, monsoonWatch, pacificEnso, titleCase } from "../../lib/data";
import { waterSummary } from "../../lib/waterSummary";
import { day } from "../../components/agriculture/waterContextFormat";
import styles from "./MonsoonPage.module.css";
import { brief } from "../../lib/pageBriefs";
import { currentFilmFigures } from "../../lib/filmLiveFigures";
import { Verse } from "../../components/Verse";
import { VERSES } from "../../lib/verses";
import { ChapterFold, PhoneFold } from "../../components/ChapterFold";
import ensoOutlook from "../../data/enso_outlook.json";

const MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthName(period: string) {
  return `${MONTHS[Number(period.slice(5, 7))]} ${period.slice(0, 4)}`;
}

/** "Jun–Sep" from the rain's month span "06-09"; "Jun" alone while a season has one month of rain. */
function rainSpan(months: string, joiner = "–") {
  const first = Number(months.slice(0, 2)), last = Number(months.slice(3));
  return first === last ? MONTHS[first] : `${MONTHS[first]}${joiner}${MONTHS[last]}`;
}

/** Names arrive from the source already presentable ("Y.S.R Kadapa", "NTR");
 *  only the all-capitals ones need casing, and title-casing the rest turns
 *  "Y.S.R" into "Y.s.r". */
function displayName(value: string) {
  return /[a-z]/.test(value) ? value : titleCase(value);
}

const ENSO_LABEL: Record<string, string> = {
  el_nino: "El Niño",
  la_nina: "La Niña",
  neutral: "Neutral",
};

// Village tanks against their own usual for the same weeks (build_tank_fill.py), shown beside the reservoirs.
const tanksBelowPct = tankFill.wetHaUsual ? Math.round(100 * (1 - tankFill.wetHaNow / tankFill.wetHaUsual)) : null;

export default function MonsoonPage() {
  const w = monsoonWatch;
  const r = w.recharge;
  const enso = w.enso;
  const rain = w.rainfall;
  // The state's own gauges and reservoir telemetry, beside the satellite record.
  const gauges = waterSummary.rain;
  const storage = waterSummary.reservoirs;
  const sw = w.elNinoRainfall.swMonsoon;
  const ne = w.elNinoRainfall.neMonsoon;
  const prior = w.seasons.filter((s) => s.year !== w.season.year);
  const priorFalling = prior.map((s) => s.fallingPct);
  const priorLow = priorFalling.length ? Math.min(...priorFalling) : null;
  const priorHigh = priorFalling.length ? Math.max(...priorFalling) : null;
  const worst = w.mandals.filter((m) => m.status !== "normal").slice(0, 25);
  const maxFalling = Math.max(...w.seasons.map((s) => s.fallingPct));
  // From January until the next season opens, the season read is the one that closed and the
  // newest readings belong to the next one.
  const newest = w.season.newestReading ?? w.season.latestMonth;
  const closed = newest > w.season.latestMonth;
  const awaits = w.season.nextSeasonAwaitsRain;

  return (
    <div className={`pageWrap ${styles.page}`}>
      <HeaderHero
        title={enso?.state === "el_nino" ? "Monsoon Watch · El Niño" : "Monsoon Watch"}
        brief={brief("/monsoon", <>{rain ? <>{rainSpan(rain.months)} {w.season.year} rain was <b>{formatNumber(Math.abs(rain.anomalyPct))}% {rain.anomalyPct < 0 ? "below" : "above"} normal</b>{rain.rankDriest === 1 ? `, the driest of ${rain.ofYears} years` : ""}; </> : null}{formatNumber(r.fallingPct)}% of mandal series sit lower than in May.</>)}
        showChips={false}
        variant="compact"
      />

      <div className="provRibbon">
        <span className="provRibbonItem"><IconDroplet /> APWRIMS monthly readings</span>
        <span className="provRibbonDot" />
        <span className="provRibbonItem"><IconCloudRain /> {rain ? rain.product.split(" monthly")[0] : "CHIRPS"} rainfall · 1981–{w.season.year}</span>
        <span className="provRibbonDot" />
        {gauges ? <><span className="provRibbonItem"><IconCloudRain /> AP DES rain gauges · to {day(gauges.end)}</span><span className="provRibbonDot" /></> : null}
        {storage ? <><span className="provRibbonItem"><IconWaves /> APWRIMS reservoirs · {day(storage.asOf)}</span><span className="provRibbonDot" /></> : null}
        <span className="provRibbonItem"><IconGlobe /> NOAA Oceanic Niño Index</span>
        <span className="provRibbonDot" />
        <span className="provRibbonItem"><IconShield /> observations + derived estimates</span>
      </div>

      <WatchEvidenceStatus />
      <nav className={`${styles.nav} jumpNav`} aria-label="Monsoon sections"><a href="#chapter-season">This season</a><Link href="/cyclones/">Cyclones →</Link><a href="#monsoon-map">Groundwater map</a><a href="#monsoon-shortfall">Shortfall</a><a href="#monsoon-queue">Review queue</a>{w.banked ? <a href="#water-banked">What it banked</a> : null}<a href="#chapter-pacific">El Niño and the Pacific</a><a href="#enso-outlook">El Niño outlook</a><a href="#monsoon-film-title">Film brief</a><a href="#chapter-heat">Heat</a><Link href="/agriculture#agriculture-brief">Agriculture review →</Link></nav>


      <h2 className="pageChapter" id="chapter-season">This season in the ground<span>what the monsoon did to groundwater, and where to look</span></h2>
      <section className={styles.season} id="season-evidence" aria-label="Season evidence">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconActivity /></span>
            {closed ? `The ${w.season.year} season, closed` : "This season so far"}
          </div>
          <span className="cardSub">
            {monthName(w.season.preMonsoonMonth)} → {monthName(w.season.latestMonth)} · {r.mandals} source series
          </span>
        </div>
        {closed ? (
          <p className="cardNote" data-testid="season-closed">
            {awaits
              ? <>June {awaits.slice(0, 4)}&rsquo;s readings are in. The {awaits.slice(0, 4)} season opens here once June&rsquo;s satellite rain is published, about three weeks after the month ends.</>
              : <>The {newest.slice(0, 4)} season opens here with June&rsquo;s readings; the newest so far are for {monthName(newest)}.</>}
          </p>
        ) : null}
        {/* Four lines first: the ground, the State's wells, the rain and the reservoirs.
            Every other season figure is in the fold beneath, with how each is measured. */}
        <div className="overviewHeadlines monsoonLead evidenceStrip">
          <div className="headlineCard headlineStatic">
            <span className="headlineKicker"><IconDroplet /> Groundwater</span>
            <strong>{formatNumber(r.fallingPct)}%<small>of mandal series lower than in May</small></strong>
            <span className="headlineText">
              {r.falling} of {r.mandals} source series
              {priorLow === null || priorHigh === null
                ? "."
                : `; the previous ${prior.length} seasons ranged ${formatNumber(priorLow)} to ${formatNumber(priorHigh)}%.`}
            </span>
            <EvidenceComparison label={`May to ${MONTHS[Number(w.season.latestMonth.slice(5, 7))]}`} value={r.fallingPct}
              reference={priorHigh} referenceLabel="Past-season high" unit="%" maximum={100} />
          </div>
          {/* The State network today, from its automatic sensors (fetch_apwrims_sensors.py), each against
              itself a year ago; it replaced the one-off September data-lake reading here. */}
          <div className="headlineCard headlineStatic" data-testid="state-network-stat">
            <span className="headlineKicker"><IconActivity /> State sensors · {day(sensors.latestReading)}</span>
            <strong>{formatNumber(Math.round((100 * sensors.state.deeperThanYearAgo) / Math.max(sensors.state.compared, 1)))}%<small>{`of ${sensors.state.compared.toLocaleString("en-IN")} sensors deeper than a year ago`}</small></strong>
            <span className="headlineText">
              {`Latest published daily snapshot; automatic recorders; each against itself on the same date last year. ${sensors.state.mandalsDeeperThanYearAgo} of ${sensors.state.mandalsReporting} mandals with sensors are deeper.`}
            </span>
            <EvidenceComparison label="Median depth" value={sensors.state.medianM}
              reference={sensors.state.medianYearAgoM} referenceLabel="A year ago" unit=" m" />
          </div>
          {rain ? (
            <div className="headlineCard headlineStatic">
              <span className="headlineKicker"><IconCloudRain /> Rain, {rainSpan(rain.months, " to ")}</span>
              <strong>{formatNumber(rain.anomalyPct)}%<small>against normal{rain.rankDriest === 1 ? `, driest of ${rain.ofYears} years` : ""}</small></strong>
              <span className="headlineText">
                {rain.product.split(" monthly")[0]}.
                {gauges ? ` State gauges since 1 June: ${formatNumber(gauges.deviationPct)}% to ${day(gauges.end)}.` : ""}
              </span>
              <EvidenceComparison label="Satellite rain" value={rain.mm} reference={rain.normalMm}
                referenceLabel="Normal" unit=" mm" />
            </div>
          ) : null}
          {storage ? (
            <div className="headlineCard headlineStatic">
              <span className="headlineKicker"><IconWaves /> Reservoirs</span>
              <strong>{formatNumber(storage.storagePct)}%<small>of capacity on {day(storage.asOf)}</small></strong>
              <span className="headlineText">{formatNumber(storage.lastYearPct)}% a year ago, across {storage.count} reservoirs.{tanksBelowPct !== null && tanksBelowPct > 0 ? ` Village tanks hold ${tanksBelowPct}% less water than usual for the time of year.` : ""}</span>
              <EvidenceComparison label="Stored / capacity" value={storage.storagePct} reference={storage.lastYearPct}
                referenceLabel="A year ago" unit="%" maximum={100} />
            </div>
          ) : null}
        </div>
        <details className="foldMore">
          <summary><span>All season figures</span><strong>{r.flaggedShort} provisional shortfall flags</strong><span>Baseline, flags, storage estimate and gauges, with how each is measured</span></summary>
          <div className="monsoonHeadline">
            <div className="monsoonStat">
              <span>Lower than in May</span>
              <strong>{formatNumber(r.fallingPct)}%</strong>
              <em>
                {r.falling} of {r.mandals} source series
                {priorLow === null || priorHigh === null
                  ? ""
                  : ` · ${formatNumber(priorLow)}–${formatNumber(priorHigh)}% in the previous ${prior.length} seasons`}
              </em>
            </div>
            <div className="monsoonStat">
              <span>Short of retained baseline</span>
              <strong>{formatNumber(r.shortOfNormalPct)}%</strong>
              <em>median shortfall {formatNumber(r.medianShortfallM)} m</em>
            </div>
            <div className="monsoonStat">
              <span>Provisional shortfall flags</span>
              <strong>{r.flaggedShort}</strong>
              <em>{r.flaggedSevere} larger shortfalls · not crop loss</em>
            </div>
            {r.volume ? (
              <div className="monsoonStat">
                <span>State storage estimate</span>
                <strong>Under review</strong>
                <em>Boundary duplicates and specific-yield assumptions require validation</em>
              </div>
            ) : null}
            {rain ? (
              <div className="monsoonStat">
                <span>Satellite rain, {rainSpan(rain.months)}</span>
                <strong>{formatNumber(rain.anomalyPct)}%</strong>
                <em>
                  {rain.product.split(" monthly")[0]} · {formatNumber(rain.mm)} mm against {formatNumber(rain.normalMm)} normal · {rain.rankDriest}
                  {rain.rankDriest === 1 ? "st" : rain.rankDriest === 2 ? "nd" : rain.rankDriest === 3 ? "rd" : "th"}
                  {" "}driest of {rain.ofYears} since {rain.firstYear}
                  {rain.notYetPublished?.length ? <> · {rain.notYetPublished.map(p => monthName(p).split(" ")[0]).join(", ")} rain not yet published</> : null}
                </em>
              </div>
            ) : null}
            {gauges ? (
              <div className="monsoonStat">
                <span>Rain gauges, since 1 Jun</span>
                <strong>{formatNumber(gauges.deviationPct)}%</strong>
                <em>
                  AP DES gauges, measured, to {day(gauges.end)} · {gauges.categories.deficient + gauges.categories.scanty + gauges.categories.noRain} of {gauges.mandals} mandals deficient or worse
                </em>
              </div>
            ) : null}
            {storage ? (
              <div className="monsoonStat">
                <span>Reservoir storage</span>
                <strong>{formatNumber(storage.storagePct)}%</strong>
                <em>of capacity at {day(storage.asOf)} · {formatNumber(storage.lastYearPct)}% a year ago · {storage.count} reservoirs</em>
              </div>
            ) : null}
          </div>
          <p className="cardNote">{r.rule}. Source-series totals are not unique boundary counts; the Agriculture review uses reconciled boundary units. Baseline review pending.</p>
        </details>
      </section>

      <p className="cardNote"><Link href="/cyclones/">Cyclone rain, storage and sensor response →</Link></p>

      <section className="card mapCard" id="monsoon-map">
        <CountedReach event="monsoon/reached-map" title="Monsoon: reached the map of where the season failed" />
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconMap /></span>
            Seasonal groundwater departures
          </div>
          <span className="cardSub">each mandal against its own ten-year normal</span>
        </div>
        <p className="cardLede">
          These are changes in each mandal&rsquo;s groundwater readings since May, compared with its
          own historical change by {monthName(w.season.latestMonth).split(" ")[0]}.
          Rainfall, pumping, geology and other local factors can contribute; this map does not attribute
          individual changes to El Niño.
        </p>
        <RechargeMap />
        {r.volume ? (
          <p className="cardNote">
            <strong>Depth change is not measured recharge or water lost.</strong> The volume view is an
            illustrative storage proxy using prototype area and specific yield, which may be interpolated
            or assigned from an aquifer proxy. It is not an extraction entitlement or an allocation estimate.
            Multiple series mapped to one boundary are left unresolved, not silently selected or added.
          </p>
        ) : null}
        {r.flaggedWithoutBoundary > 0 ? (
          <p className="cardNote">
            {r.flaggedWithoutBoundary} flagged source series are <strong>not on this map</strong>: they
            never reconciled to a boundary polygon, so there is nothing to shade. They are in the table below and
            in the export. A map that quietly omitted them would be worse than one that says so.
          </p>
        ) : null}
      </section>

      <section className="card" id="monsoon-shortfall">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconAlert /></span>
            Where the shortfall is
          </div>
          <span className="cardSub">district median, metres against own normal</span>
        </div>
        <RowFold id="monsoon-shortfall-rows" total={w.districts.length} visible={8} noun="districts">
        <div className="tableWrap capped">
          <table className="dataTable compact">
            <thead>
              <tr>
                <th>District</th>
                <th>Source series</th>
                <th>This season</th>
                <th>Typical</th>
                <th>Shortfall</th>
                <th>Flagged</th>
              </tr>
            </thead>
            <tbody>
              {w.districts.map((d, i) => (
                <tr key={d.district} {...foldAt(i, 8)}>
                  <td>{displayName(d.district)}</td>
                  <td>{d.mandals}</td>
                  <td>{d.thisSeasonM > 0 ? "+" : ""}{formatNumber(d.thisSeasonM)} m</td>
                  <td>{d.typicalM > 0 ? "+" : ""}{formatNumber(d.typicalM)} m</td>
                  <td className={d.shortfallM > 0 ? "bad" : "good"}>
                    {d.shortfallM > 0 ? "+" : ""}{formatNumber(d.shortfallM)} m
                  </td>
                  <td>{d.shortMandals}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </RowFold>
        <p className="cardNote">
          A positive depth change means the water table fell between May and {monthName(w.season.latestMonth)}.
          These district medians summarise retained source-series comparisons; they are not area-weighted
          recharge estimates. Historical-baseline approval remains pending.
        </p>
      </section>

      <section className="card" id="monsoon-queue">
        <CountedReach event="monsoon/reached-flagged" title="Monsoon: reached the flagged mandal list" />
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconDroplet /></span>
            Provisional groundwater review queue
          </div>
          <span className="cardSub">
            {r.flaggedShort} source series · {worst.length} shown, largest departure first
          </span>
        </div>
        <div className="watchActions">
          <ExportMonsoonWatchButton />
          <span>
            All {r.flaggedShort} source-series rows with their own numbers. Baseline and identity verification
            are required before operational use; this is not an irrigation instruction.
          </span>
        </div>
        <RowFold id="monsoon-queue-rows" total={worst.length} visible={8} noun="rows">
        <div className="tableWrap capped">
          <table className="dataTable compact">
            <thead>
              <tr>
                <th>Mandal</th>
                <th>District</th>
                <th>Aquifer</th>
                <th>This season</th>
                <th>Typical</th>
                <th>Shortfall</th>
                <th title="Illustrative estimate: depth departure x specific yield x prototype area">Storage proxy</th>
                <th>Recorded depth</th>
              </tr>
            </thead>
            <tbody>
              {worst.map((m, i) => (
                <tr key={m.mandalUuid} {...foldAt(i, 8)}>
                  <td>
                    {displayName(m.mandal)}
                    {m.status === "severe" ? <span className="sevPill">severe</span> : null}
                  </td>
                  <td>{displayName(m.district)}</td>
                  <td>{m.aquifer.replace("_", " ")}</td>
                  <td>{m.thisSeasonM > 0 ? "+" : ""}{formatNumber(m.thisSeasonM)} m</td>
                  <td>{m.typicalM > 0 ? "+" : ""}{formatNumber(m.typicalM)} m</td>
                  <td className="bad">+{formatNumber(m.shortfallM)} m</td>
                  <td>{m.shortfallMm3 === null ? "–" : `${formatNumber(m.shortfallMm3)} Mm³`}</td>
                  <td>{formatNumber(m.latestDepthM)} m bgl</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </RowFold>
        <p className="cardNote">
          A mandal is flagged only when it misses its own normal by at least {formatNumber(1)} m{" "}
          <strong>and</strong> by at least twice its own year-to-year spread. Either test alone fails: metres
          alone flag every naturally swinging hard-rock mandal, and spread alone flags a delta mandal that moved
          twenty centimetres more than usual. <Link href="/methodology">How this is built</Link>.
        </p>
      </section>

      {w.banked ? <section className="card" id="water-banked" aria-label="What the season banked">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconDroplet /></span>
            What the season banked
          </div>
          <span className="cardSub">water-table fluctuation, the official assessment&rsquo;s method · net of pumping</span>
        </div>
        <WaterBanked />
      </section> : null}

      <PhoneFold title="Canal water this season" summary="Released at the headworks, read weekly">
      <CanalWater />
      </PhoneFold>

      <PhoneFold title="The official post-monsoon window" summary="Pre-monsoon to post-monsoon, the comparison the assessment makes">
      <section className="card" id="post-monsoon" aria-label="The official window">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconActivity /></span>
            {Number(monsoonWatch.season.latestMonth.slice(5, 7)) >= 11 ? "The official window has closed" : "The official window closes in November"}
          </div>
          <span className="cardSub">pre-monsoon to post-monsoon, the comparison the assessment makes</span>
        </div>
        <PostMonsoonWindow />
      </section>
      </PhoneFold>

      <PhoneFold title="How deep it goes, season by season" summary="Change from May, every season against its historical range">
      <section className="card">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconWaves /></span>
            How deep it goes, season by season
          </div>
          <span className="cardSub">source-series median change from May · {r.mandals} series</span>
        </div>
        <RechargeTrajectory />
        <p className="cardNote">
          Plotted as change from May, with a historical range from the retained comparison seasons.
          A rise or fall in water level alone does not isolate recharge from pumping, geology or changes in monitoring.
        </p>
      </section>
      </PhoneFold>

      <h2 className="pageChapter" id="chapter-space">From space<span>the season&rsquo;s rain as it fell, and the water it left, weighed from orbit</span></h2>
      <PhoneFold title="The season’s rain, day by day, from space" summary="NASA IMERG, every rain satellite merged into one picture a day">
      <section className="card" id="rain-from-space" aria-labelledby="rain-from-space-title">
        <div className="cardHead">
          <div className="cardTitle" id="rain-from-space-title">
            <span className="titleIcon"><IconCloudRain /></span>
            The season&rsquo;s rain, day by day, from space
          </div>
          <span className="cardSub">NASA IMERG, {rainFilm.days[0].slice(8, 10).replace(/^0/, "")} June to {rainFilm.days[rainFilm.days.length - 1].slice(8, 10).replace(/^0/, "")} November {rainFilm.days[0].slice(0, 4)}</span>
        </div>
        <p className="cardNote">
          Every rain-measuring satellite, merged into one picture a day: watch the monsoon reach the State, stall through the breaks, and give way
          to the two cyclones at the end. The bars under it are the State&rsquo;s average for each day; the totals check the satellite against the
          State&rsquo;s own gauges before the picture is trusted.
        </p>
        <RainFilm d={rainFilm as unknown as RainFilmData} />
      </section>
      </PhoneFold>

      <PhoneFold title="Water weighed from orbit" summary="GRACE satellites and the State’s wells tell the same story">
      <section className="card" id="water-from-space" aria-labelledby="water-from-space-title">
        <CountedReach event="monsoon/reached-space" title="Monsoon: reached water from space" />
        <div className="cardHead">
          <div className="cardTitle" id="water-from-space-title">
            <span className="titleIcon"><IconWaves /></span>
            An instrument in orbit and a tape in a well tell the same story
          </div>
          <span className="cardSub">GRACE and GRACE-FO, {graceFilm.months[0].slice(0, 4)} to {graceFilm.latest.month.slice(0, 4)}</span>
        </div>
        <p className="cardNote">
          Two satellites flying 220 km apart feel the pull of the water below them: a region holding more water pulls a little harder.
          Month by month since 2002, that is how much water Andhra Pradesh held against its 2004–09 average, soil, rivers and groundwater together.
          The State&rsquo;s wells, measured by hand and by sensor, rise and fall with it. Rust is less water than usual, cyan more.
        </p>
        <GraceFilm d={graceFilm as unknown as GraceFilmData} />
        <p className="cardNote">
          GRACE sees a region a few hundred kilometres across, not a mandal: it says how the whole State is doing, and the wells say where.
          Mascons: CSR RL06.3 (University of Texas at Austin), from NASA&rsquo;s GRACE and the NASA and GFZ GRACE-FO missions; no measurements from
          July 2017 to May 2018, between the two missions. Wells: APWRIMS monthly readings, the median mandal against its own average, drawn on the
          satellite&rsquo;s scale at {graceFilm.agreement.cmPerMetre} cm of water per metre of water table.
        </p>
      </section>
      </PhoneFold>

      {/* Context chapters, folded to their one line so the page stays on what the monsoon did to groundwater. */}
      <ChapterFold id="chapter-pacific" title="El Niño and the Pacific" sub="the ocean behind the rain, as context and never as a forecast"
        summary={<>NOAA&rsquo;s {ensoOutlook.alert} is in force, with El Niño peaking near +{ensoOutlook.peak.medianC.toFixed(1)} °C over {ensoOutlook.peak.label}.
          {sw && sw.elNinoAnomalyPct !== null ? ` In the ${sw.elNinoYears} El Niño years since ${sw.firstYear}, the south-west monsoon ran ${Math.abs(sw.elNinoAnomalyPct).toFixed(1)}% below normal on average, and below normal in ${sw.elNinoBelowNormal} of them.` : ""}</>}>
      <div className="monsoonGrid">
        <section className="card">
          <div className="cardHead">
            <div className="cardTitle">
              <span className="titleIcon"><IconWaves /></span>
              How widespread it is, year by year
            </div>
            <span className="cardSub">share of source series lower than in May</span>
          </div>
          <div className="seasonBars">
            {w.seasons.map((s) => (
              <div className={`seasonBar ${s.year === w.season.year ? "current" : ""}`} key={s.year}>
                <span className="seasonBarLabel">{s.year}</span>
                <span className="seasonBarTrack">
                  <span
                    className="seasonBarFill"
                    style={{ width: `${Math.round((s.fallingPct / maxFalling) * 100)}%` }}
                  />
                </span>
                <span className="seasonBarValue">{formatNumber(s.fallingPct)}%</span>
                <span className="seasonBarOni">
                  {s.oniJjaC === null ? "–" : `${s.oniJjaC > 0 ? "+" : ""}${s.oniJjaC.toFixed(2)}`}
                </span>
              </div>
            ))}
          </div>
          <p className="cardNote">
            Right-hand column is the Oceanic Niño Index for that June–August. It is shown for context and is
            <strong> not</strong> an input to the groundwater-depth comparisons. It is used to group years in the historical rainfall analysis below.
          </p>
        </section>

        <section className="card">
          <div className="cardHead">
            <div className="cardTitle">
              <span className="titleIcon"><IconGlobe /></span>
              Ocean state
            </div>
            <span className="cardSub">NOAA CPC, updated monthly</span>
          </div>
          {enso ? (
            <>
              <div className={`ensoDial ${enso.state}`}>
                <span className="ensoState">{ENSO_LABEL[enso.state]}</span>
                <strong>
                  {enso.oniC > 0 ? "+" : ""}
                  {enso.oniC.toFixed(2)} °C
                </strong>
                <em>
                  {enso.season} {enso.asOf.slice(0, 4)} · {enso.strength}
                  {enso.trend3moC === null
                    ? ""
                    : ` · ${enso.trend3moC > 0 ? "+" : ""}${enso.trend3moC.toFixed(2)} °C in three months`}
                </em>
              </div>
              <EnsoTrail />
              <p className="cardNote">
                {enso.index}. The traditional ONI episode criterion uses at least five overlapping seasons
                at or above +0.5 °C (warm) or at or below −0.5 °C (cool). Current conditions and official
                declarations also consider atmospheric evidence; this index is not a local forecast.
              </p>
            </>
          ) : (
            <p className="cardNote">No index available.</p>
          )}
        </section>
      </div>

      <EnsoOutlook />

      <MonsoonFilm live={currentFilmFigures()} />

      <section className="card pacificEvidenceSection" id="pacific-evidence">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconWaves /></span>
            Pacific evidence explorer
          </div>
          <span className="cardSub">monthly ocean reconstruction, {pacificEnso.months[0].month} to{" "}
            {pacificEnso.months[pacificEnso.months.length - 1].month}</span>
        </div>
        <p className="cardLede">
          El Niño is a recurring warming of the central and eastern equatorial Pacific, coupled with changes
          in atmospheric circulation. The film explains the mechanism; this record shows how ocean
          temperature anomalies evolved. Rainfall over India also depends on the Indian Ocean and local weather.
        </p>
        <PacificEnso />
        <details className="pacificSourceNotes">
        <summary>Source and index notes</summary>
        <p className="cardNote">
          {pacificEnso.source}. Earth imagery: {pacificEnso.basemapSource}. The figure beside each month is that
          <strong> single month&rsquo;s</strong> average anomaly in the Niño 3.4 box. The published index,{" "}
          {enso ? `the ${enso.oniC > 0 ? "+" : ""}${enso.oniC.toFixed(2)} °C quoted above` : "the one quoted above"}, is a
          three-month running mean of the same box, so it lags a fast-rising month and reads lower. Computed here
          against a 1991–2020 baseline, the running mean lands within about 0.2 °C of NOAA&rsquo;s published
          value throughout this event.
        </p>
        </details>
      </section>

      <section className="card">
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconGlobe /></span>
            From ocean context to local groundwater evidence
          </div>
          <span className="cardSub">observations, association and derived estimates</span>
        </div>
        <ElNinoChain />
        <p className="cardNote">
          The ocean index, gridded rainfall estimates and groundwater source readings are different kinds
          of evidence. The ocean-rain link is a historical statistical association,
          not a mechanism this site models or a forecast for an individual district.
          Groundwater movement also reflects pumping and local conditions.
        </p>
      </section>

      {sw && ne ? (
        <section className="card">
          <div className="cardHead">
            <div className="cardTitle">
              <span className="titleIcon"><IconCloudRain /></span>
              Andhra Pradesh rainfall in El Niño-like years
            </div>
            <span className="cardSub">
              {rain ? rain.product.split(" monthly")[0] : "CHIRPS"}, {sw.firstYear}–{sw.lastYear}, mandal means
            </span>
          </div>
          <RainfallHistory />
          <div className="ensoSeasons">
            {[
              { key: "sw", label: "South-west monsoon", months: "June–September", c: sw },
              { key: "ne", label: "North-east monsoon", months: "October–December", c: ne },
            ].map(({ key, label, months, c }) => (
              <div className="ensoSeasonCard" key={key}>
                <span className="ensoSeasonName">{label}</span>
                <span className="ensoSeasonMonths">{months} · {formatNumber(c.meanMm)} mm normal</span>
                <strong className={c.elNinoAnomalyPct !== null && c.elNinoAnomalyPct < 0 ? "bad" : "good"}>
                  {c.elNinoAnomalyPct !== null && c.elNinoAnomalyPct > 0 ? "+" : ""}
                  {formatNumber(c.elNinoAnomalyPct)}%
                </strong>
                <em>average across {c.elNinoYears} El Niño-like years</em>
                <div className="ensoSeasonFacts">
                  <span>
                    Below normal in <strong>{c.elNinoBelowNormal} of {c.elNinoYears}</strong> El Niño-like years,
                    against {c.belowNormalAllYears} of {c.allYears} years overall.
                  </span>
                  {c.elNinoRangePct ? (
                    <span>
                      Individual El Niño-like years ranged{" "}
                      <strong>
                        {formatNumber(c.elNinoRangePct[0])}% to {c.elNinoRangePct[1] > 0 ? "+" : ""}
                        {formatNumber(c.elNinoRangePct[1])}%
                      </strong>
                      .
                    </span>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
          <p className="cardNote">
            Historical composites use years whose JJA (summer) or OND (winter) ONI is at least +0.5 °C,
            not a count of independent confirmed events. Small samples and other climate influences limit
            interpretation. These averages are neither a local forecast nor evidence that El Niño caused a particular loss.
          </p>
          <details className="pacificSourceNotes">
            <summary>Why the ocean index is context and never a prediction</summary>
            <p className="cardNote">
              Adding the Oceanic Niño Index to the three-month forecast was tested on rolling origin and made it{" "}
              <strong>worse</strong>: 1.78 m to 1.85 m mean error, and worse in every aquifer. Two El Niño
              events inside the training record are not enough to learn a response from, so the model does not
              use it. Groundwater changes come from the readings and rainfall estimates from CHIRPS.
              ONI is used to group historical rainfall years for comparison, not to forecast local outcomes.
            </p>
          </details>
        </section>
      ) : null}

      </ChapterFold>

      <ChapterFold id="chapter-heat" title="Heat" sub="the other cost of a dry year"
        summary={`${apTemperature.records.ghcn_cams.warmestYear} was the State’s warmest year in the ${apTemperature.records.ghcn_cams.label} record since ${apTemperature.records.ghcn_cams.firstYear}. Two gridded temperature records, as context, never a forecast.`}>
      <section className="card" id="monsoon-heat">
        <CountedReach event="monsoon/reached-heat" title="Monsoon: reached the temperature record" />
        <div className="cardHead">
          <div className="cardTitle">
            <span className="titleIcon"><IconActivity /></span>
            The other cost: heat
          </div>
          <span className="cardSub">
            {apTemperature.records.ghcn_cams.firstYear}–{apTemperature.records.ghcn_cams.lastYear} ·
            two independent records
          </span>
        </div>
        <p className="cardLede">
          Two gridded historical temperature products provide climate context. Their trends and El Niño-year
          composites differ; neither is a field temperature measurement, attribution of a local heat event,
          or a forecast of crop water demand.
        </p>
        <TemperatureRecord />
        <details className="pacificSourceNotes">
        <summary>Sources and method</summary>
        <p className="cardNote">
          Sources: {Object.values(apTemperature.records).map((r) => `${r.label} (${r.note})`).join("; ")}.
          Sampled by how much of each grid cell falls inside the state, weighted by latitude.{" "}
          <strong>No rate is published as a single figure and nothing here is projected forward</strong>. This
          site carries no climate model, and the same rule keeps the ocean index out of the groundwater
          forecast.
        </p>
        </details>
      </section>
      </ChapterFold>
    <Verse verse={VERSES.rain} />
    </div>
  );
}
