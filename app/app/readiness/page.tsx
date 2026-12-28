import Link from "next/link";
import { HeaderHero } from "../../components/HeaderHero";
import { WatchEvidenceStatus } from "../../components/WatchEvidenceStatus";
import { ReportDownloads } from "../../components/ReportDownloads";
import { nwdp } from "../../lib/nwdp";
import { refreshReceipt } from "../../lib/refreshReceipt";
import { fieldSignals } from "../../lib/fieldSignalsServer";
import { sensors } from "../../lib/sensors";
import enso from "../../data/enso_outlook.json";
import { IconClock } from "../../components/icons";
import { datasetManifest, formatPeriod, mapGeometry } from "../../lib/data";
import { waterSummary } from "../../lib/waterSummary";
import { droughtWatch } from "../../lib/droughtWatch";
import { stateSummary } from "../../lib/stateSummary";
import styles from "../../components/governance/Governance.module.css";
import { brief } from "../../lib/pageBriefs";

const gates = [
  ["01 / Authority", "Authorized source access", "Written source-use approval, a verified ingestion contract and retained refresh receipts. Public portal access alone does not confer operational authority."],
  ["02 / Identity", "Official administrative crosswalk", "Official boundary polygons, district and mandal identifiers, and resolution of ambiguous or unmatched source series."],
  ["03 / Validation", "Approved methods & field checks", "Independent field corroboration, cohort-specific error limits and approval of the seasonal baseline. Model performance is not a certification."],
  ["04 / Agriculture", "Crop and supply evidence", "Authorized e-Panta / APAIMS crop aggregates (APWRIMS already holds crop-sown and crop-stress dashboards behind a login), crop stage, irrigated area, and verified outlet links with delivery records. CWC maps show project footprints. Gauge rainfall, soil moisture and reservoir storage are connected as dated context. No crop-loss or allocation claims yet."],
  ["05 / Operations", "Accountable review workflow", "Named departmental reviewers, action records, escalation rules, security review and service monitoring before dispatch."],
  ["06 / Release", "AWARE acceptance", "Agreed schema, access controls, test environment, error handling and approval. Current payloads are unreleased drafts."],
];

function receiptLabel(status: string) {
  switch (status) {
    case "retained": return "Previous data retained";
    case "kept": return "Not checked this run";
    case "unavailable": return "Unavailable";
    case "refreshed": return "Fetched";
    default: return "Fetch unverified";
  }
}

export default function ReadinessPage() {
  const { counts: c, periods: p, refreshStatus: r } = datasetManifest;
  // AWARE's water modules with nothing issued: the gap this site's watches cover.
  const quietModules = (stateSummary.awareModules ?? [])
    .filter(m => ["GROUNDWATER", "DRY_SPELL", "EL_NINO"].includes(m.module) && m.advisories === 0 && m.alerts === 0)
    .map(m => m.module.toLowerCase().replace("_", " ").replace("el nino", "El Niño"));
  const field = refreshReceipt("field_signals", fieldSignals.generatedAt);
  const water = refreshReceipt("apwrims_context", waterSummary.generatedAt);
  const feed = (receipt: typeof field, key: string) => {
    const status = receipt.status(key);
    return { fetch: status === "refreshed" ? receipt.date : receiptLabel(status), status };
  };
  const { weather, assessment, vegetation } = fieldSignals;
  const sources: Array<{ name: string; type: string; period: string; fetch?: string | null; link?: string; detail: string; status?: string }> = [
    { name: "Automatic groundwater sensors", type: "Measured depth · daily", period: sensors.latestReading.slice(0, 10), fetch: sensors.fetchedAt.slice(0, 10), link: sensors.url,
      detail: `${sensors.state.active.toLocaleString("en-IN")} of ${sensors.state.stations.toLocaleString("en-IN")} recorders reported within ${sensors.activeHours} hours of collection. ${sensors.quality.held} records held out and ${sensors.quality.review} active readings flagged for review.` },
    { name: "Groundwater assessment (INGRES)", type: "Annual extraction and recharge", period: assessment?.year ?? "No assessment", ...feed(field, "assessment"),
      link: field.status("assessment") === "refreshed" ? assessment?.url : undefined,
      detail: `CGWB and the State Ground Water Department. ${field.status("assessment") === "retained" ? "The last check on " + field.date + " failed. The previous annual figures remain in use." : "Annual extraction pressure is separate from measured water depth."}` },
    { name: "ECMWF weather via Open-Meteo", type: "Forecast · rain and evaporation", period: weather ? "Issued " + weather.issued : "No forecast", ...feed(field, "weather"), link: weather?.url,
      detail: "Model inputs for the crop-water calculation. Field verification is needed before acting." },
    { name: "NOAA CPC El Niño outlook", type: "Pacific climate outlook", period: "Issued " + enso.issued, fetch: enso.fetchedAt.slice(0, 10), link: enso.urls.discussion, detail: "Seasonal probabilities for the Pacific. Local rainfall can differ from past El Niño seasons." },
    { name: "APWRIMS-format history", type: "Recorded depth / m bgl", period: formatPeriod(p.latestObservationPeriod), fetch: r?.apwrims.fetchDate, link: "https://apwrims.ap.gov.in/mis/groundwater/levels", detail: `${c.historySeriesCount} history series in the published dataset. ${r?.apwrims.status === "retained_local_input" ? "Retained local input; a full-source fetch receipt is not supplied." : "See the refresh receipt for scope."} Authorization pending.` },
    { name: "Monthly well archive · AP Ground Water Department", type: "NWDP · historical depth", period: `${nwdp.archive.first} to ${nwdp.archive.last}`, fetch: nwdp.sources["monthly.csv"].retrieved, link: nwdp.sources["monthly.csv"].catalogue,
      detail: `${nwdp.archive.included.toLocaleString("en-IN")} retained readings across ${nwdp.archive.mandals} mandals. Dated snapshot with gaps and varying site counts. State wells may overlap with APWRIMS.` },
    { name: "Canal network · CWC", type: "NWDP · project map", period: "Published " + nwdp.sources["canal.zip"].published, fetch: nwdp.sources["canal.zip"].retrieved, link: nwdp.sources["canal.zip"].catalogue,
      detail: `${nwdp.irrigation.features.toLocaleString("en-IN")} AP canal features. Routes cross ${nwdp.irrigation.withCanals} approximate outlines. A mapped route does not establish flow.` },
    { name: "Irrigation command areas · CWC", type: "NWDP · project map", period: "Published " + nwdp.sources["cwc.zip"].published, fetch: nwdp.sources["cwc.zip"].retrieved, link: nwdp.sources["cwc.zip"].catalogue,
      detail: `${nwdp.irrigation.projects} projects include ${nwdp.irrigation.ongoing} marked ongoing. Combined areas overlap ${nwdp.irrigation.withCommand} outlines. The share measures mapped area only. Actual irrigation is unknown.` },
    { name: "NASA / NDMC GRACE-DA", type: "Satellite-model / percentile", period: formatPeriod(p.graceValidPeriod) || "Valid period not supplied", fetch: p.graceFetchDate, link: "https://nasagrace.unl.edu/", detail: "Regional model context. The model date appears only when all three grids match the dated NASA / NDMC release." },
    { name: "CHIRPS v3 rainfall", type: "Satellite-gauge / mm", period: formatPeriod(p.rainfallValidPeriod), fetch: r?.rainfall.fetchDate, link: "https://www.chc.ucsb.edu/data/chirps", detail: `${c.rainfallContextCoverage} prototype polygons have climate context. Rainfall is not measured recharge or a well reading.` },
    ...(waterSummary.rain ? [{ name: "AP DES rain gauges (via APWRIMS)", type: "Measured / mm", period: `${waterSummary.rain.start} to ${waterSummary.rain.end}`, ...feed(water, "rainfall"), link: waterSummary.rain.url, detail: `${waterSummary.rain.gauges.toLocaleString("en-IN")} gauges across ${waterSummary.rain.mandals} mandals, against the department's normal for the water year. Public dashboard data; source-use authorization pending.` }] : []),
    ...(waterSummary.soil ? [{ name: "NRSC soil moisture (via APWRIMS)", type: "Modelled / % of capacity", period: waterSummary.soil.asOf ?? "date unconfirmed", ...feed(water, "soilMoisture"), link: waterSummary.soil.url, detail: `VIC land-surface model at 0.05°, ${waterSummary.soil.mandals} mandals at four depths, set against the same date since ${waterSummary.soil.firstYear}. Rainfall-driven model, not a field probe.` }] : []),
    ...(waterSummary.reservoirs ? [{ name: "Reservoir storage & releases (via APWRIMS)", type: "Measured / TMC, cusecs", period: waterSummary.reservoirs.asOf?.slice(0, 16).replace("T", " ") ?? "time unknown", ...feed(water, "reservoirs"), link: waterSummary.reservoirs.url, detail: `${waterSummary.reservoirs.count} major and medium reservoirs; ${waterSummary.reservoirs.staleCount} not reporting for 3+ days. Releases are measured at the headworks. Field receipts remain unknown.` }] : []),
    { name: "NOAA STAR cropland vegetation", type: "Field signals · weekly index", period: vegetation?.averaged.at(-1)?.approxEnd ?? "Not supplied", ...feed(field, "vegetation"), link: vegetation?.url, detail: "Latest week in the cropland-weighted vegetation check. The drought assessment below covers all vegetation." },
    ...(droughtWatch.sources.vci ? [{ name: "NOAA STAR vegetation health (VCI)", type: "Satellite index / 0–100", period: `weeks to about ${droughtWatch.sources.vci.averaged[droughtWatch.sources.vci.averaged.length - 1].approxEnd}`, fetch: "Not supplied", link: droughtWatch.sources.vci.url, detail: "VIIRS, 4 km, weekly, against the record since 1981; read per mandal for the Drought Watch's remote-sensing indicator. All vegetation, not cropland alone: the drought manual prefers 56–500 m NDVI/NDWI from the State Remote Sensing Centre or MNCFC." }] : []),
    ...(stateSummary.state ? [{ name: "AWARE groundwater feed & mandal geography (AI Living Labs data lake)", type: "Measured snapshot / m; official boundaries", period: `${stateSummary.readingDates.first ?? "?"} to ${stateSummary.readingDates.last ?? "?"}`, fetch: stateSummary.generatedAt.slice(0, 10), link: "https://ailivinglabs.ap.gov.in/government-data", detail: `${stateSummary.state.stationsTotal.toLocaleString("en-IN")} stations; one recent reading per mandal beside our monthly series (its May value matches ours in ${stateSummary.summary.preMonsoonSameAsOurMay} of ${stateSummary.summary.preMonsoonComparable}). Mandal geography gives official outlines, LGD codes and constituencies. Pulled by a signed-in user, not by the weekly job.${quietModules.length ? ` AWARE's own ${quietModules.join(", ")} modules showed no advisories or alerts at the pull.` : ""}` }] : []),
    { name: "TerraClimate", type: "Modelled climate / mm", period: formatPeriod(p.etValidPeriod), fetch: r?.evapotranspiration.fetchDate, link: "https://www.climatologylab.org/terraclimate.html", detail: "Annual reference context, not current telemetry. Rain minus actual ET excludes pumping and does not establish aquifer recharge." },
  ];
  return <div className="pageWrap">
    <HeaderHero title="Evidence & Release Readiness" brief={brief("/readiness", `Sensors through ${sensors.latestReading.slice(0, 10)}. Monthly wells through ${formatPeriod(p.latestObservationPeriod)}.`)} showChips={false} variant="compact" />
    <section className={styles.section} aria-labelledby="coverage-title">
      <div className={styles.heading}><div><span className={styles.eyebrow}>Published evidence / {datasetManifest.generatedAt.slice(0, 10)}</span><h2 id="coverage-title">Groundwater coverage</h2><p>Counts refer to this prototype geography, not a certified census of AP administrative units.</p></div><a className="linkAction" href="#exports">Export evidence pack</a></div>
      <div className={styles.metrics}>
        <div className={styles.metric}><strong>{c.modelledRecordCount}</strong><span>Modelled units</span><small>Nowcast, not a field reading</small></div>
        <div className={styles.metric}><strong>{c.measuredOnlyCount}</strong><span>Measured-only units</span><small>No released nowcast</small></div>
        <div className={styles.metric}><strong>{c.boundaryOnlyCount + c.noDataCount}</strong><span>Groundwater gaps</span><small>Not classified as healthy</small></div>
        <div className={styles.metric}><strong>{`${mapGeometry.official_summary?.outlines ?? 0}/${mapGeometry.mandals.length}`}</strong><span>Official mandal outlines</span><small>{`${mapGeometry.mandals.length - (mapGeometry.official_summary?.outlines ?? 0)} still prototype`}</small></div>
      </div>
      <div className={styles.coverage} aria-label={`${c.modelledRecordCount} modelled, ${c.measuredOnlyCount} measured only, ${c.boundaryOnlyCount + c.noDataCount} gaps`}>
        <span style={{ flex: c.modelledRecordCount, background: "var(--teal)" }} /><span style={{ flex: c.measuredOnlyCount, background: "var(--amber)" }} /><span style={{ flex: c.boundaryOnlyCount + c.noDataCount, background: "var(--muted-2)" }} />
      </div>
      <div className={styles.legend}><span><i style={{ background: "var(--teal)" }} />Modelled</span><span><i style={{ background: "var(--amber)" }} />Measured only</span><span><i style={{ background: "var(--muted-2)" }} />Groundwater gap</span></div>
      <p className={styles.note}>Model targets span {formatPeriod(p.modelTargetPeriodRange.start)} to {formatPeriod(p.modelTargetPeriodRange.end)}; {p.modelTargetPeriodRange.latestTargetCount} target the latest month. Only the three-month forecast is released beyond them.</p>
    </section>
    <WatchEvidenceStatus />
    <section id="sources" className={styles.section} aria-labelledby="ledger-title">
      <div className={styles.heading}><div><span className={styles.eyebrow}>Source ledger</span><h2 id="ledger-title">Source dates and refresh status</h2><p>Each row shows the period covered and when the file was collected. The site publishes snapshots.</p></div></div>
      <div className={styles.ledger}>{sources.map(source => <article className={styles.source} key={source.name} data-status={source.status}>
        <div><strong>{source.link ? <a href={source.link} target="_blank" rel="noreferrer">{source.name}</a> : source.name}</strong><small>{source.type}</small></div>
        <div><small>Valid / reference period</small><strong>{source.period}</strong></div>
        <div><small>Fetch record</small><strong>{source.fetch || "Not supplied"}</strong></div>
        <details><summary>Coverage and limits</summary><p>{source.detail}</p></details>
      </article>)}</div>
    </section>
    <section className={styles.section} aria-labelledby="gates-title">
      <div className={styles.heading}><div><span className={styles.eyebrow}>Operational release gates</span><h2 id="gates-title">Requirements for official use</h2><p>No completion percentage: each gate needs its own evidence and acceptance.</p></div></div>
      <div className={styles.gates}>{gates.map(([step, title, detail]) => <article key={title} className={styles.gate}><span className={styles.eyebrow}>{step}</span><h3>{title}</h3><span className={styles.pending}><IconClock /> Pending acceptance</span><p>{detail}</p></article>)}</div>
    </section>
    <section className={styles.section} id="exports" aria-labelledby="downloads-title">
      <div className={styles.heading}><div><span className={styles.eyebrow}>Snapshot exports</span><h2 id="downloads-title">Download the evidence</h2><p>Generated from the loaded dataset: the evidence and model pack carries the manifest, the hashes of every input and the caveats; the CSVs carry the figures. An export does not make a prototype figure official. This week&rsquo;s one-page briefing is the <Link href="/digest/">weekly digest</Link>.</p></div></div>
      <ReportDownloads />
      <details className="rawTable"><summary>Earlier pipeline reports: an archive, not current evidence</summary>
        <p className={styles.note}>These early-phase reports keep their original scope and may contain seed inputs or superseded methods. Use the evidence pack above for the current data contract and evaluation.</p>
        <ul>{["phase1c_nasa_sampling_summary", "phase1c_fusion_summary", "phase1d_public_measured_data_summary", "phase1d_public_vs_satellite_fusion_summary"].map(name => <li key={name}><a className="linkAction" href={`https://github.com/prucodes/ap-groundwater-fusion/blob/main/reports/${name}.md`} target="_blank" rel="noreferrer">{name.replace(/_/g, " ")}</a></li>)}</ul>
      </details>
    </section>
  </div>;
}
