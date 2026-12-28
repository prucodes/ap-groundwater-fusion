import { holdOutlook } from "./forecastReliability";
import dashboardSummaryJson from "../data/dashboard_summary.json";
import groundwaterRecordsJson from "../data/mandal_groundwater_records_v2.json";
import observationSeriesJson from "../data/mandal_observation_series_v2.json";
import modelCardJson from "../data/model_card.json";
import datasetManifestJson from "../data/dataset_manifest.json";
import readinessJson from "../data/source_readiness.json";
import satelliteSamplesJson from "../data/satellite_station_samples.json";
import mapGeometryJson from "../data/ap_map_display.json";
import districtGeometryJson from "../data/ap_district_geometry.json";
import mandalHeatJson from "../data/ap_mandal_heat.json";
import nasaProvenanceJson from "../data/nasa_provenance.json";
import monsoonWatchJson from "../data/monsoon_watch.json";
import assessmentTrajectoryJson from "../data/assessment_trajectory.json";
import seawaterWatchJson from "../data/seawater_watch.json";
import villageOffsetsJson from "../data/village_offsets_summary.json";
import fieldQueueJson from "../data/field_queue.json";
import pacificEnsoJson from "../data/enso_pacific.json";
import apTemperatureJson from "../data/ap_temperature.json";
import type {
  DashboardSummary,
  DistrictGeometry,
  DistrictLayerKey,
  GroundwaterRecordCollectionV2,
  MandalGroundwaterRecordV2,
  MandalGroundwaterView,
  MandalHeat,
  MandalHeatLayerKey,
  MapGeometry,
  ReadinessItem,
  SatelliteSample,
  StatusBucket,
} from "./types";

export type DatasetManifestV2 = {
  manifestVersion: "2.0.0";
  dataContractVersion: "2.0.0";
  generatedAt: string;
  refreshStatus?: Record<string, { status: string; fetchDate: string | null; checkedAt?: string | null }>;
  counts: {
    boundaryFeatureCount: number;
    rawSourceSeriesCount: number;
    seriesWithoutBoundaryCount: number;
    seriesSharingBoundaryCount: number;
    observationRowCount: number;
    historySeriesCount: number;
    modelledRecordCount: number;
    measuredOnlyCount: number;
    boundaryOnlyCount: number;
    noDataCount: number;
    districtCount: number;
    rainfallContextCoverage: number;
    climateBalanceCoverage: number;
    graceDistrictContextCoverage: number;
    extractionCategoryCoverage: number;
  };
  periods: {
    latestObservationPeriod: string | null;
    modelTargetPeriodRange: { start: string | null; end: string | null; latestTargetCount: number };
    graceValidPeriod: string | null;
    graceFetchDate: string | null;
    rainfallValidPeriod: string | null;
    etValidPeriod: string | null;
    modelBuildTimestamp: string;
    uiGenerationTimestamp: string;
  };
  artifacts: {
    active: Array<Record<string, unknown>>;
    legacy: Array<Record<string, unknown>>;
  };
};

export type ModelCard = {
  modelName: string;
  modelVersion: string;
  buildTimestamp: string;
  evaluations: {
    temporalNowcast: {
      evaluationPeriod: { start: string; end: string };
      sampleCount: number;
      eligibleCohort: string;
      model: { maeM: number; rmseM: number; r2: number };
      baseline: { name: string; maeM: number };
      terrainCohorts: Record<string, { sampleCount: number; maeM: number; empiricalCoveragePct: number }>;
      /** The rule the model has to beat: carry the last reading forward. */
      lastReadingBaseline: { name: string; maeM: number; skillPct: number };
      /** One statewide average hides the error where a reader's water sits. */
      depthBands: { band: string; sampleCount: number; maeM: number; lastReadingMaeM: number }[];
    };
    spatialEstimation: {
      validation: string;
      mandalCount: number;
      reportedMetric: { maeM: number; rmseM: number; r2: number };
    };
    directForecast: {
      releasedHorizons: number[];
      horizons: Array<{
        horizonMonths: number;
        sampleCount: number;
        model: { maeM: number };
        baselines: { noChange: { maeM: number }; seasonal: { maeM: number } };
        releaseStatus: string;
      }>;
    };
    crossNetworkComparison: {
      sampleCount: number;
      maeM: number;
      rmseM: number;
      correlation: number;
      limitations: string[];
    };
    intervalEvaluation: {
      intervalType: string;
      nominalCoveragePct: number;
      empiricalCoveragePct: number;
      meanWidthM: number;
      sampleCount: number;
    };
  };
  forecastRelease: { releasedHorizons: number[]; status: string; reason: string };
  disclosures: Record<string, string>;
};

type ObservationSeriesBundle = {
  contractVersion: "2.0.0";
  series: Record<
    string,
    {
      mandalId: string;
      unit: "m_bgl";
      aggregationMethod: string;
      observations: Array<{ period: string; value: number }>;
    }
  >;
};

export type MonsoonWatch = {
  contractVersion: string;
  generatedAt: string;
  // latestMonth is the month the season is read at. From January until the next season opens the
  // newest reading is later; nextSeasonAwaitsRain names the June whose rain that season waits for.
  season: { year: number; preMonsoonMonth: string; latestMonth: string; monthsElapsed: number;
    newestReading?: string; nextSeasonAwaitsRain?: string | null };
  enso: {
    asOf: string;
    season: string;
    oniC: number;
    state: "el_nino" | "la_nina" | "neutral";
    strength: string;
    trend3moC: number | null;
    source: string;
    index: string;
    recent: Array<{ date: string; season: string; oniC: number }>;
  } | null;
  recharge: {
    mandals: number;
    falling: number;
    fallingPct: number;
    shortOfNormal: number;
    shortOfNormalPct: number;
    flaggedShort: number;
    flaggedSevere: number;
    flaggedWithoutBoundary: number;
    medianShortfallM: number;
    volume: {
      shortfallMm3: number;
      mandals: number;
      ofMandals: number;
      areaKm2: number;
      asDepthMm: number | null;
      note: string;
    } | null;
    byAquifer: Array<{
      aquifer: string;
      mandals: number;
      medianShortfallM: number;
      medianSpecificYield: number;
      shortfallMm3: number;
      fallingPct: number;
    }>;
    rule: string;
  };
  /** What the season put into the ground, by water-table fluctuation (GEC-2015). */
  banked: {
    mandals: number;
    rising: number;
    bankedMm3: number;
    rainMm3: number;
    sharePct: number | null;
    medianSharePct: number;
    /** Below this much season rain a share is a ratio of its denominator, so none is published. */
    shareFloorMm: number;
    thinRain: number;
    /** Mandals that banked more than their rain: canal seepage and return flow, not rainfall. */
    aboveRain: number;
    method: string;
  } | null;
  seasons: Array<{
    year: number;
    mandals: number;
    medianChangeM: number;
    fallingPct: number;
    oniJjaC: number | null;
  }>;
  trajectory: Array<{
    year: number;
    current: boolean;
    points: Array<{ month: number; changeM: number }>;
  }>;
  rainfallHistory: {
    months: string;
    meanMm: number;
    years: Array<{
      year: number;
      mm: number;
      anomalyPct: number;
      oniJjaC: number | null;
      state: "el_nino" | "la_nina" | "neutral";
    }>;
  } | null;
  rainfall: {
    months: string;
    mm: number;
    normalMm: number;
    anomalyPct: number;
    rankDriest: number;
    ofYears: number;
    firstYear: number;
    source: string;
    product: string;
    /** Groundwater months the satellite rain has not reached yet (CHIRPS posts ~3 weeks after a month). */
    notYetPublished?: string[];
  } | null;
  elNinoRainfall: {
    swMonsoon: MonsoonComposite | null;
    neMonsoon: MonsoonComposite | null;
    afterElNino?: AfterElNino | null;
  };
  districts: Array<{
    district: string;
    mandals: number;
    thisSeasonM: number;
    typicalM: number;
    shortfallM: number;
    shortMandals: number;
  }>;
  mandals: Array<{
    mandalUuid: string;
    boundaryIndex: number | null;
    district: string;
    mandal: string;
    aquifer: string;
    thisSeasonM: number;
    typicalM: number;
    shortfallM: number;
    specificYield: number | null;
    areaKm2: number | null;
    shortfallMm3: number | null;
    /** Rise since May: positive where the table came up. */
    riseM: number;
    bankedMm3: number | null;
    seasonRainMm: number | null;
    bankedSharePct: number | null;
    spreadM: number;
    latestDepthM: number;
    comparableYears: number;
    severity: number;
    status: "severe" | "short" | "normal";
  }>;
};

export type MonsoonComposite = {
  years: number;
  firstYear: number;
  lastYear: number;
  elNinoYears: number;
  elNinoAnomalyPct: number | null;
  laNinaYears: number;
  laNinaAnomalyPct: number | null;
  meanMm: number;
  elNinoBelowNormal: number;
  belowNormalAllYears: number;
  allYears: number;
  elNinoRangePct: [number, number] | null;
  elNinoYearDetail: Array<{ year: number; mm: number; anomalyPct: number }>;
  byDistrict: Array<{
    district: string;
    elNinoAnomalyPct: number;
    elNinoYears: number;
    meanMm: number;
    elNinoBelowNormal?: number;
    /** This season's share of the district's annual normal rain. */
    shareOfAnnualPct?: number;
  }>;
};

/** The southwest monsoon in the year after an El Niño winter, statewide. */
export type AfterElNino = {
  rule: string;
  meanMm: number;
  firstYear: number;
  lastYear: number;
  allYears: number;
  allYearsBelowNormal: number;
  all: { years: number; belowNormal: number; meanAnomalyPct: number };
  veryStrong: { years: number; belowNormal: number; meanAnomalyPct: number; thresholdC: number };
  detail: Array<{ year: number; afterWinter: number; oniOndC: number; mm: number; anomalyPct: number }>;
};

export const monsoonWatch = monsoonWatchJson as unknown as MonsoonWatch;

export type TrajectoryBand = "deepening" | "steady" | "rising";
export type TrajectoryMandal = {
  district: string; mandal: string; boundaryIndex: number | null;
  category: string; stagePct: number | null;
  driftMPerYear: number; band: TrajectoryBand;
  years: number; firstYear: number; lastYear: number;
};
export type AssessmentTrajectory = {
  assessmentYear: string;
  previousYear: string | null;
  rule: string;
  mandalsScored: number;
  counts: Record<string, Record<TrajectoryBand, number>>;
  officialMovement: {
    units: number; changedCategory: number; medianSwingPct: number | null;
    overTwentyPoints: number; overFortyPoints: number;
    examples: Array<{ unit: string; from: string; to: string; fromPct: number; toPct: number; changePct: number }>;
  };
  review: TrajectoryMandal[];
  recovering: TrajectoryMandal[];
};
export const assessmentTrajectory = assessmentTrajectoryJson as unknown as AssessmentTrajectory;

/** Ground elevation minus depth to water: where the table stands below sea level,
 * and how that sits against the official salinity classification. */
export type SeawaterRow = {
  district: string; mandal: string; depthM: number; groundM: number;
  groundP10M: number; reliefM: number; headM: number; headP10M: number; category: string | null;
};
export type SeawaterWatch = {
  generatedAt: string; observationPeriod: string | null; scored: number;
  method: string; elevationSource: string; classificationSource: string; caveat: string;
  deepWellThresholdM: number; belowSeaLevel: number; salinityUnits: number;
  medianHeadSalinityM: number | null; medianHeadOtherM: number | null;
  bands: Array<{ band: string; mandals: number; salinity: number; salinityPct: number | null }>;
  confirmed: Array<Pick<SeawaterRow, "district" | "mandal" | "depthM" | "groundM" | "headM" | "category">>;
  setAsideDeepWells: Array<Pick<SeawaterRow, "district" | "mandal" | "depthM" | "headM" | "category">>;
  watch: SeawaterRow[];
};
export const seawaterWatch = seawaterWatchJson as unknown as SeawaterWatch;

/** Whether a level can be given per village: the summary the card needs, not the
 * 626 village rows, which stay in village_offsets.json for the brief. */
export type VillageDose = { readings: number; residualErrorM: number; wells: number };
export type VillageOffsets = {
  generatedAt: string; method: string; caveat: string;
  source: { apWells: number; apReadings: number; period: string };
  coverage: { villages: number; villagesPinned: number; mandals: number; mandalsWithSpread: number };
  spread: { medianVillageSpreadM: number; proxyPoor: number; proxyFair: number };
  persistence: { persistentSharePct: number; wellsScored: number };
  splitHalf: { status?: string; protocol?: string; wellsScored: number; pastPredictsFutureR: number; mandalMeanAppliedMaeM: number; withLearnedOffsetMaeM: number; reductionPct: number };
  byAquifer: Array<{ aquifer: string; wells: number; mandalMeanAppliedMaeM: number; withLearnedOffsetMaeM: number }>;
  staticCovariateNull: { predictedOffsetMaeM: number; predictedOffsetR2: number; mandalMeanMaeM: number };
  dugWell: { wells: number; persistence: number; r: number; dose: VillageDose[]; forwardDose: VillageDose[]; forwardBaselineM: number | null } | null;
  boreWell: { wells: number; r: number; dose: VillageDose[]; forwardDose: VillageDose[]; forwardBaselineM: number | null } | null;
};
export const villageOffsets = villageOffsetsJson as unknown as VillageOffsets;

/** Where a reading would be worth most: the interval width, the people and the
 * irrigated area, each as a rank among all mandals, multiplied. */
export type FieldQueueRow = {
  rank: number; index: number; district: string; mandal: string;
  intervalWidthM: number; people: number; irrigatedKm2: number; irrigatedPct: number;
  stagePct: number | null; category: string | null; confidence: string | null;
  belowSeaLevel: boolean; disagrees: string | null;
  rankParts: { uncertainty: number; people: number; irrigated: number };
};
export type FieldQueue = {
  generatedAt: string; method: string; caveat: string;
  scored: number; published: number; minIrrigatedKm2: number;
  populationSource: string; populationCaveat: string;
  totals: { peopleInTopTwenty: number; irrigatedKm2InTopTwenty: number;
            belowSeaLevelInTop: number; disagreeInTop: number };
  queue: FieldQueueRow[];
};
export const fieldQueue = fieldQueueJson as unknown as FieldQueue;

/** Context beside the groundwater, from APWRIMS's other public dashboards.
 * Each section carries its own as-of date and may be null if never fetched. */
export type RainCategory = "excess" | "normal" | "deficient" | "scanty" | "noRain";
export type ReleaseKind = "canal" | "spill" | "river" | "losses" | "drinking" | "industry" | "power";
type ContextIdentity = { uuid: string; district: string | null; mandal: string; boundaryIndex: number | null; boundaryMatch: string | null };
export type SoilMoistureMandal = ContextIdentity & {
  /** Available soil moisture, % of capacity, aligned to soilMoisture.depthsCm. */
  pct: number[];
  weekAgoPct: number | null;
  baseline: { years: number; median: number; min: number; max: number; rankDriest: number; ofYears: number } | null;
};
export type GaugeRainMandal = ContextIdentity & {
  lgdCode: string | null;
  actualMm: number;
  normalMm: number;
  deviationPct: number;
  category: RainCategory | null;
  rainyDays: number | null;
  gauges: number | null;
  lastMonth: { actualMm: number | null; normalMm: number | null };
};
export type ReservoirTotals = {
  count: number;
  capacityTmc: number;
  storageTmc: number;
  storagePct: number | null;
  lastYearStorageTmc: number;
  lastYearPct: number | null;
  monsoonStartStorageTmc: number;
};
export type Reservoir = {
  name: string;
  type: "major" | "medium" | "outside_ap";
  district: string | null;
  basin: string;
  capacityTmc: number | null;
  storageTmc: number | null;
  storagePct: number | null;
  lastYearStorageTmc: number | null;
  lastYearPct: number | null;
  monsoonStartStorageTmc: number | null;
  inflowCusecs: number | null;
  outflowCusecs: number | null;
  observedAt: string | null;
  stale: boolean;
  releases: Array<{ outlet: string; kind: ReleaseKind; cusecs: number }>;
};
type ContextSource = { source: string; url: string };
export type WaterContext = {
  contractVersion: string;
  generatedAt: string;
  portal: string;
  authorizationStatus: string;
  note: string;
  soilMoisture: (ContextSource & {
    kind: "modelled";
    measure: string;
    asOf: string | null;
    asOfNote: string | null;
    /** Days from the model run to the fetch; a week or more means the portal has paused. Absent in files before 25 Nov 2026. */
    ageDays?: number | null;
    weekAgo: string;
    depthsCm: number[];
    headlineDepthCm: number;
    baseline: { rule: string; firstYear: number | null; lastYear: number | null; minYears: number; yearsSkippedEmpty: number[]; yearsDroppedAsDuplicates: number[] };
    summary: { mandals: number; mapped: number; withBaseline: number; medianPct: number | null; driestOnRecord: number; belowOwnMedian: number };
    mandals: SoilMoistureMandal[];
  }) | null;
  rainfall: (ContextSource & {
    kind: "measured";
    window: { start: string; end: string; label: string; lastMonth: string };
    normalBasis: string;
    categoryRule: string;
    state: { actualTmc: number; normalTmc: number; deviationPct: number | null; basis: string; gauges: number };
    categories: Record<RainCategory, number>;
    summary: { mandals: number; mapped: number };
    mandals: GaugeRainMandal[];
  }) | null;
  reservoirs: (ContextSource & {
    kind: "measured";
    asOf: string | null;
    oldestObservation: string | null;
    units: { storage: string; flow: string };
    releaseNote: string;
    staleAfterDays: number;
    staleCount: number;
    state: ReservoirTotals;
    byType: Array<ReservoirTotals & { type: string }>;
    byBasin: Array<ReservoirTotals & { basin: string }>;
    reservoirs: Reservoir[];
    upstreamOutsideAp: Reservoir[];
  }) | null;
};

/* The water-context data itself lives in its own modules, never in this one:
   this file reaches client bundles, and the bundler keeps every JSON it imports
   whether or not a page uses it. lib/waterContext.ts holds the full file
   (server-rendered code only, ~0.5 MB); lib/waterSummary.ts the state and
   district digest (a few KB, safe anywhere); lib/waterMandals.ts the per-mandal
   map values (maps only). */

/** The browser-safe digest of the water context, built by
 * phase3_levels/fetch_apwrims_context.py from the same payload. */
export type WaterDistrictContext = {
  district: string;
  key: string;
  rain?: { actualMm: number; normalMm: number; deviationPct: number; category: RainCategory | null };
  soil?: { mandals: number; medianPct: number; withBaseline: number; belowOwnMedian: number; driestOnRecord: number };
  reservoirs?: { count: number; capacityTmc: number; storageTmc: number; storagePct: number | null; lastYearPct: number | null };
};
/** October to December so far: season-to-date district gauge figures less the same at 30 September. */
export type NeMonsoonSoFar =
  | { status: "notStarted"; start: string; end: string }
  | { status: "unavailable"; error: string }
  | { status: "underway" | "complete"; start: string; end: string; basis: string; meanActualMm: number | null; meanNormalMm: number | null;
      deviationPct: number | null; districts: Array<{ district: string; actualMm: number; normalMm: number; deviationPct: number | null; category: RainCategory | null }> };

export type EnsoOutlook = {
  contractVersion: string;
  fetchedAt: string;
  source: string;
  kind: "forecast";
  licence: string;
  urls: { discussion: string; probabilities: string; strengths: string; outlook: string };
  index: string;
  strengthBands: { weak: number; moderate: number; strong: number; veryStrong: number };
  issued: string;
  next: string | null;
  alert: string;
  synopsis: string;
  probabilities: Array<{ season: string; label: string; laNina: number; neutral: number; elNino: number }>;
  strengths: Array<{ season: string; label: string; laNinaVeryStrong: number; laNinaStrong: number; laNinaModerate: number; laNinaWeak: number;
    neutral: number; elNinoWeak: number; elNinoModerate: number; elNinoStrong: number; elNinoVeryStrong: number }>;
  outlook: Array<{ season: string; label: string; p5: number; p15: number; p25: number; p50: number; p75: number; p85: number; p95: number }>;
  peak: { season: string; label: string | null; medianC: number; likelyRangeC: [number, number] };
  caveat: string;
};

export type WaterSummary = {
  contractVersion: string;
  generatedAt: string;
  authorizationStatus: string;
  rain: { start: string; end: string; deviationPct: number | null; gauges: number; mandals: number; categories: Record<RainCategory, number>; url: string;
    neMonsoon?: NeMonsoonSoFar | null } | null;
  soil: { asOf: string | null; ageDays?: number | null; weekAgo: string; depthCm: number; firstYear: number | null; lastYear: number | null; url: string;
    mandals: number; medianPct: number | null; belowOwnMedian: number; withBaseline: number; driestOnRecord: number } | null;
  reservoirs: { asOf: string | null; staleCount: number; url: string; count: number; capacityTmc: number; storageTmc: number;
    storagePct: number | null; lastYearPct: number | null; byBasin: Array<{ basin: string; capacityTmc: number; storagePct: number | null; lastYearPct: number | null }> } | null;
  districts: WaterDistrictContext[];
};
/** "DISTRICT|MANDAL" (geometry names) -> [gauge-rain departure %, soil % at the headline depth, soil rank (1 = driest), years ranked]. */
export type WaterMandalValues = {
  fields: ["rainDeviationPct", "soilPct", "soilRankDriest", "soilOfYears"];
  rain: { start: string; end: string } | null;
  soil: { asOf: string | null; depthCm: number } | null;
  values: Record<string, [number | null, number | null, number | null, number | null]>;
};

export type PacificEnsoData = {
  contractVersion: string;
  window: { lon0: number; lon1: number; lat0: number; lat1: number };
  basemap: string;
  aspect: number;
  andhraPradesh: { xPct: number; yPct: number };
  months: Array<{ month: string; file: string; nino34C: number; nino34ThreeMonthC: number | null }>;
  source: string;
  basemapSource: string;
};

export const pacificEnso = pacificEnsoJson as PacificEnsoData;

export type TemperatureRecordSeries = {
  label: string;
  note: string;
  source: string;
  cells: number;
  gridDegrees: number;
  canRankYears: boolean;
  firstYear: number;
  lastYear: number;
  warmestYear: number;
  warmestAnomalyC: number;
  series: Array<{ year: number; anomalyC: number }>;
  enso: {
    elNinoYears: number;
    laNinaYears: number;
    elNinoAnomalyC: number;
    laNinaAnomalyC: number;
    differenceC: number;
    pValue: number;
    trendRSquared: number;
    trendCPerDecade: number;
  } | null;
};

export type ApTemperature = {
  contractVersion: string;
  baseline: string;
  records: Record<string, TemperatureRecordSeries>;
  agreement: {
    warmestYear: number | null;
    warmestYearFrom: string[];
    bothWarming: boolean;
    bothHotterInElNino: boolean;
    trendRangeCPerDecade: [number, number];
  };
  publishes: string;
};

export const apTemperature = apTemperatureJson as unknown as ApTemperature;

/** The site is served under a project subpath on Pages, so anything in public/
 *  needs it prepended. next.config.mjs already exports it for exactly this;
 *  the crystal page reads the same variable. */
export const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export const groundwaterRecordCollection = groundwaterRecordsJson as GroundwaterRecordCollectionV2;
export const groundwaterRecords = groundwaterRecordCollection.records;
export const observationSeries = (observationSeriesJson as ObservationSeriesBundle).series;
export const modelCard = modelCardJson as ModelCard;
export const datasetManifest = datasetManifestJson as DatasetManifestV2;

function viewStatus(record: MandalGroundwaterRecordV2): {
  bucket: StatusBucket;
  status: string;
  action: string;
} {
  if (record.assessment.monitoringStatus === "insufficient_data") {
    return { bucket: "Insufficient Data", status: "Insufficient data", action: "Review source coverage or collect a field observation." };
  }
  if (record.assessment.monitoringStatus === "verify") {
    return { bucket: "Verify", status: "Field verification needed", action: "Review the observation history and field-verify before use." };
  }
  if (record.assessment.monitoringStatus === "stress") {
    return { bucket: "Stress", status: "Groundwater stress indicator", action: "Review the measured history and field-verify conditions." };
  }
  if (record.assessment.monitoringStatus === "watch") {
    return { bucket: "Watch", status: "Monitoring watch", action: "Continue monitoring and review the next measured observation." };
  }
  return { bucket: "Normal", status: "Stable monitoring indicator", action: "Continue routine monitoring." };
}

/** Only months still ahead of this edition and its last measurement are outlooks.
 * Keep the original, dated records available to the historical ledger. */
function futureOutlook(record?: MandalGroundwaterRecordV2) {
  const f = record?.forecast;
  if (!f || record?.assessment.depthReviewPeriod || f.releaseStatus !== "released" || f.targetDate <= f.issueDate.slice(0, 7)
    || f.targetDate <= datasetManifest.periods.uiGenerationTimestamp.slice(0, 7)
    || f.targetDate <= (record?.observation?.observationPeriod ?? "")) return null;
  return f;
}

export function currentOutlook(record?: MandalGroundwaterRecordV2) {
  const f = futureOutlook(record);
  return record && f && holdOutlook(record.identity.mandalId, record.observation?.latestMeasuredValue, f.originPeriod) ? null : f;
}

export const mandals: MandalGroundwaterView[] = groundwaterRecords.map((record, index) => {
  const outlook = currentOutlook(record);
  const series = observationSeries[record.identity.mandalId]?.observations ?? [];
  const values = series.map((row) => row.value);
  const historicalMedian = values.length ? median(values) : null;
  const average = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
  const measured = record.observation?.latestMeasuredValue ?? null;
  const nowcast = record.nowcast?.value ?? null;
  const intervalWidth =
    record.nowcast ? record.nowcast.upper - record.nowcast.lower : null;
  const status = viewStatus(record);
  const bandCheck = record.assessment.observationVsModelBand;
  const balanceCategory = record.signals.climateBalance.category;
  return {
    id: record.identity.mandalId,
    rank: index + 1,
    mandal_name: record.identity.mandalName,
    district_name: record.identity.districtName,
    coverage_status: record.identity.coverageStatus,
    observation_record_count: record.observation?.observationRecordCount ?? 0,
    observation_month_count: record.observation?.uniqueObservationMonthCount ?? 0,
    physical_station_count: record.observation?.physicalStationCount ?? null,
    latest_observation_period: record.observation?.observationPeriod ?? "",
    median_groundwater_mbgl: historicalMedian === null ? null : Math.round(historicalMedian * 100) / 100,
    avg_groundwater_mbgl: average === null ? null : Math.round(average * 100) / 100,
    estimate_mbgl: nowcast,
    estimate_period: record.nowcast?.targetPeriod ?? null,
    estimate_band_p10: record.nowcast?.lower ?? null,
    estimate_band_p90: record.nowcast?.upper ?? null,
    obs_model_gap_m:
      measured !== null && nowcast !== null && record.nowcast?.targetPeriod === record.observation?.observationPeriod ? Math.round(Math.abs(measured - nowcast) * 100) / 100 : null,
    forecast_withheld: !outlook && !!futureOutlook(record),
    forecast_mbgl: outlook?.value ?? null,
    forecast_band_p10: outlook?.lower ?? null,
    forecast_band_p90: outlook?.upper ?? null,
    forecast_target_period: outlook?.targetDate ?? null,
    forecast_horizon_months: outlook?.horizonMonths ?? null,
    depth_review_period: record.assessment.depthReviewPeriod,
    series_regime_start: record.assessment.seriesRegimeStart ?? null,
    obs_outside_band: bandCheck?.outsideModelBand ?? null,
    obs_band_excess_m: bandCheck?.excessBeyondBandM ?? null,
    obs_band_excess_ratio: bandCheck?.excessAsShareOfBandWidth ?? null,
    display_mbgl: measured,
    display_basis: measured !== null ? "measured" : "modelled",
    trend_m_per_yr: record.assessment.measuredTrendMPerYear,
    groundwater_percentile: record.signals.graceDa.groundwaterPercentile,
    measured_wetness_percentile: null,
    rootzone_percentile: record.signals.graceDa.rootZonePercentile,
    surface_percentile: record.signals.graceDa.surfacePercentile,
    rainfall_mm: record.signals.rainfall.amountMm,
    annual_et_mm: record.signals.evapotranspiration.amountMm,
    water_balance_mm: record.signals.climateBalance.amountMm,
    water_balance_status:
      balanceCategory === "positive" ? "Surplus" : balanceCategory === "negative" ? "Deficit" : balanceCategory === "neutral" ? "Balanced" : "",
    sensor_satellite_agreement: record.assessment.contextAgreement,
    confidence_label: titleCase(record.quality.confidenceClass),
    status: status.status,
    status_bucket: status.bucket,
    recommended_action: status.action,
    data_quality_notes: `${record.quality.observationHistoryMonths} observation months; ${record.identity.coverageStatus.replaceAll("_", " ")}.`,
    extraction_category: (record.signals as { extractionCategory?: string }).extractionCategory as
      | MandalGroundwaterView["extraction_category"]
      | undefined ?? null,
    boundary_source: record.identity.boundarySource,
    boundary_official_flag: record.identity.boundaryStatus === "official",
    measured_input_label: "Latest measured mandal aggregate",
    measured_input_source: "APWRIMS-format history",
    satellite_input_label: "Regional GRACE-DA model-assimilated context",
    rainfall_input_label: "CHIRPS rainfall context",
    water_balance_input_label: "Rainfall minus actual ET climate indicator",
    official_result: false,
    aware_apwrims_action_preview: {
      district_name: record.identity.districtName,
      mandal_name: record.identity.mandalName,
      status: status.status,
      confidence_label: titleCase(record.quality.confidenceClass),
      recommended_action: status.action,
      source_caveat: "Unreleased preview; field verification and official schema required.",
    },
  };
});

/* dashboard_summary.json is a July snapshot that the weekly pipeline never
   rewrites, so every figure shown from it is derived here from the files the
   pipeline does refresh. GRACE-DA comes from the provenance stats: the mean over
   district centroids sampled on this fetch. (The district file keeps an older
   value where a centroid returned nodata, so its mean mixes fetch dates.) */
const liveRasters = (nasaProvenanceJson as { rasters: Array<{ raster_name: string; mean: number | null; count: number }> }).rasters;
function rasterMean(prefix: string): number | null {
  return liveRasters.find((r) => r.raster_name.startsWith(prefix))?.mean ?? null;
}
const liveHeat = mandalHeatJson as MandalHeat;
const liveHeatValues = Object.values(liveHeat.values);

export const dashboardSummary = {
  ...(dashboardSummaryJson as DashboardSummary),
  summary: {
    ...(dashboardSummaryJson as DashboardSummary).summary,
    mandals_analyzed: datasetManifest.counts.modelledRecordCount,
    sample_fetch_date: datasetManifest.periods.graceFetchDate ?? "",
    prototype_notice: modelCard.disclosures.officialUse,
    avg_groundwater_percentile: rasterMean("gws_"),
    avg_rootzone_percentile: rasterMean("rtzsm_"),
    avg_surface_percentile: rasterMean("sfsm_"),
    avg_rainfall_mm: meanOf(liveHeatValues.map((v) => v.rainfall_mm)),
    rainfall_period: liveHeat.rainfall_period,
    avg_water_balance_mm: meanOf(liveHeatValues.map((v) => v.water_balance_mm)),
    balance_year: liveHeat.balance_year,
    deficit_mandals: liveHeatValues.filter((v) => v.water_balance_status === "Deficit").length,
    below_zero_mandals: liveHeatValues.filter((v) => typeof v.water_balance_mm === "number" && v.water_balance_mm < 0).length,
  },
} as DashboardSummary;

/** District centroids GRACE-DA groundwater was sampled at on this fetch. */
export const graceDistrictCount = liveRasters.find((r) => r.raster_name.startsWith("gws_"))?.count ?? 0;
export const readinessItems = readinessJson as ReadinessItem[];
export const satelliteSamples = satelliteSamplesJson as SatelliteSample[];
export const mapGeometry = mapGeometryJson as unknown as MapGeometry;

/** Statewide: how many outlines come from the State's official boundaries. */
export const boundarySummary = (() => {
  const s = mapGeometry.official_summary;
  if (!s || !s.outlines) return "Public prototype boundaries, not official APWRIMS/APSAC/RTGS boundaries.";
  return `${s.outlines} of ${mapGeometry.mandals.length} mandal outlines are rebuilt from the State's official boundary points (AWARE); the rest are public prototypes.`;
})();

/** Footers: what still stands between this build and an official result. */
export const officialStatusLine = (() => {
  const s = mapGeometry.official_summary;
  const outlines = s?.outlines ? ` · ${s.outlines} of ${mapGeometry.mandals.length} mandal outlines official (AWARE, rebuilt)` : "";
  return `Not official until the APWRIMS export is authorised${outlines}`;
})();

/** One mandal's outline: official (rebuilt from AWARE vertices) or prototype. */
export function boundaryLabel(feature: { src?: string } | null | undefined) {
  return feature?.src === "official" ? "official boundary (AWARE, rebuilt)" : "public prototype boundary";
}

/** The geometry feature for a mandal record id, if mapped. */
export function geometryForMandal(id: string) {
  return mapGeometry.mandals.find((x) => mandalByMapKey(x.d, x.m)?.id === id) ?? null;
}
/* District rainfall in ap_district_geometry.json is an April 2026 snapshot: the
   pipeline rewrites only that file's GRACE fields. It is derived here from the
   weekly per-mandal CHIRPS means instead, with their period. */
const baseDistrictGeometry = districtGeometryJson as DistrictGeometry;
const rainByDistrict = new Map<string, number[]>();
for (const [key, value] of Object.entries(liveHeat.values)) {
  if (value.rainfall_mm === null) continue;
  const district = key.split("|")[0];
  rainByDistrict.set(district, [...(rainByDistrict.get(district) ?? []), value.rainfall_mm]);
}
const liveDistrictRain = baseDistrictGeometry.districts.map((d) =>
  meanOf(rainByDistrict.get(d.d.toUpperCase()) ?? [], 1),
);
const presentRain = liveDistrictRain.filter((v): v is number => v !== null);
export const districtGeometry: DistrictGeometry = {
  ...baseDistrictGeometry,
  rainfall_period: liveHeat.rainfall_period,
  layers: {
    ...baseDistrictGeometry.layers,
    rainfall_mm: {
      ...baseDistrictGeometry.layers.rainfall_mm,
      min: presentRain.length ? Math.min(...presentRain) : 0,
      max: presentRain.length ? Math.max(...presentRain) : 1,
    },
  },
  districts: baseDistrictGeometry.districts.map((d, i) => ({ ...d, rainfall_mm: liveDistrictRain[i] })),
};

export type NasaRaster = {
  raster_name: string;
  label: string;
  signal: string;
  source_url: string;
  fetch_date: string;
  file_size_kb: number;
  sha256_short: string;
  resolution_deg: string;
  resolution_km: string;
  crs: string;
  width: string;
  height: string;
  nodata: string;
  dtype: string;
  min: number;
  mean: number;
  max: number;
  count: number;
};
export type NasaProvenance = {
  source: string;
  station_points_sampled: number;
  total_null_or_nodata_samples: number;
  fetch_date: string;
  rasters: NasaRaster[];
  data_label: string;
};
export const nasaProvenance = nasaProvenanceJson as NasaProvenance;

function hexLerp(a: string, b: string, t: number): string {
  const pa = [parseInt(a.slice(1, 3), 16), parseInt(a.slice(3, 5), 16), parseInt(a.slice(5, 7), 16)];
  const pb = [parseInt(b.slice(1, 3), 16), parseInt(b.slice(3, 5), 16), parseInt(b.slice(5, 7), 16)];
  const c = pa.map((v, i) => Math.round(v + (pb[i] - v) * Math.max(0, Math.min(1, t))));
  return `#${c.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

/** Generic heat color: diverging (deficit→surplus) for balance, sequential otherwise. */
/** The sequential ramp, light and dark: on the dark theme the low end starting at near-white
 *  drew Andhra Pradesh as a white shape, so there it rises from deep blue to bright teal. */
export const SEQ_RAMP = { light: ["#cfe3ef", "#0e6f95"], dark: ["#16324a", "#3fc1dc"] } as const;
export const seqGradient = (dark = false) => `linear-gradient(90deg, ${SEQ_RAMP[dark ? "dark" : "light"].join(", ")})`;

export function heatColor(value: number | null, min: number, max: number, diverging: boolean, dark = false): string {
  if (value === null || value === undefined) return dark ? "#24364e" : "#dfe6ef";
  const t = Math.max(0, Math.min(1, (value - min) / (max - min || 1)));
  if (diverging) {
    return t < 0.5 ? hexLerp("#c65a46", "#e7cf86", t * 2) : hexLerp("#e7cf86", "#4f9268", (t - 0.5) * 2);
  }
  const [low, high] = SEQ_RAMP[dark ? "dark" : "light"];
  return hexLerp(low, high, t);
}

/** Choropleth color for a district layer value. */
export function districtLayerColor(key: DistrictLayerKey, value: number | null, dark = false): string {
  const { min, max } = districtGeometry.layers[key];
  return heatColor(value, min, max, key === "water_balance_mm", dark);
}

/* ---------------- Mandal heat (statewide, all ~670 mandals) ---------------- */

export const mandalHeat = mandalHeatJson as MandalHeat;

/* ---------------- Estimated levels (β) — Phase 3 metres engine ---------------- */

export type MandalLevelEstimate = {
  mandal: string;
  district: string;
  mkey: string;
  lat: number;
  lon: number;
  aquifer: "hard_rock" | "alluvial" | "coastal" | string;
  as_of: string;
  observed_mbgl: number;
  estimate_mbgl: number;
  band_p10: number;
  band_p90: number;
  trend_m_per_yr: number | null;
};
export type LevelsEstimateBundle = {
  generated: string;
  label: string;
  n_mandals: number;
  backtest: {
    forecast_rmse_m: number;
    forecast_mae_m: number;
    forecast_r2: number;
    vs_persistence_pct: number;
    by_terrain_mae_m: Record<string, number>;
  };
  mandals: MandalLevelEstimate[];
};
const temporalEvaluation = modelCard.evaluations.temporalNowcast;
export const levelsEstimates: LevelsEstimateBundle = {
  generated: modelCard.buildTimestamp,
  label: "Modelled temporal nowcasts; not official APWRIMS results",
  n_mandals: datasetManifest.counts.modelledRecordCount,
  backtest: {
    forecast_rmse_m: temporalEvaluation.model.rmseM,
    forecast_mae_m: temporalEvaluation.model.maeM,
    forecast_r2: temporalEvaluation.model.r2,
    vs_persistence_pct: Math.round(
      (1 - temporalEvaluation.model.maeM / temporalEvaluation.baseline.maeM) * 100,
    ),
    by_terrain_mae_m: Object.fromEntries(
      Object.entries(temporalEvaluation.terrainCohorts).map(([key, value]) => [key, value.maeM]),
    ),
  },
  mandals: groundwaterRecords
    .filter((record) => record.nowcast !== null)
    .map((record) => ({
      mandal: record.identity.mandalName,
      district: record.identity.districtName,
      mkey: record.identity.mandalId,
      lat: 0,
      lon: 0,
      aquifer: record.quality.terrainCohort ?? "unknown",
      as_of: record.nowcast!.targetPeriod,
      observed_mbgl: record.observation!.latestMeasuredValue,
      estimate_mbgl: record.nowcast!.value,
      band_p10: record.nowcast!.lower,
      band_p90: record.nowcast!.upper,
      trend_m_per_yr: record.assessment.measuredTrendMPerYear,
    })),
};

/** Sequential depth color: shallow (good, teal) → deep (stressed, amber/red). */
export function depthColor(mbgl: number | null): string {
  if (mbgl === null || mbgl === undefined) return "#dfe6ef";
  // 0 m (shallow) -> 20 m (deep); clamp
  const t = Math.max(0, Math.min(1, mbgl / 20));
  return t < 0.5 ? hexLerp("#2f8f6b", "#e7cf86", t * 2) : hexLerp("#e7cf86", "#bf4b3b", (t - 0.5) * 2);
}

function mandalHeatEntry(district: string, mandal: string) {
  return mandalHeat.values[`${district.toUpperCase()}|${mandal.toUpperCase()}`];
}

export function mandalHeatValue(district: string, mandal: string, layer: MandalHeatLayerKey): number | null {
  return mandalHeatEntry(district, mandal)?.[layer] ?? null;
}

export function mandalHeatStatus(district: string, mandal: string): string {
  return mandalHeatEntry(district, mandal)?.water_balance_status ?? "";
}

export function mandalHeatColor(layer: MandalHeatLayerKey, district: string, mandal: string, dark = false): string {
  const { min, max } = mandalHeat.layers[layer];
  return heatColor(mandalHeatValue(district, mandal, layer), min, max, layer === "water_balance_mm", dark);
}
export const prototypeNotice = dashboardSummary.summary.prototype_notice;

export function formatNumber(value: number | string | null | undefined, suffix = "") {
  if (value === null || value === undefined || value === "") return "No data";
  const numeric = typeof value === "number" ? value : Number(value);
  if (Number.isNaN(numeric)) return String(value);
  return `${numeric.toLocaleString("en-IN", { maximumFractionDigits: 2 })}${suffix}`;
}

export function titleCase(value: string) {
  // Names written as initials in the State's own records. Declared here: titleCase runs while this module loads.
  const keepCapitals = ["NTR"];
  return value
    .split(/[\s_]+/)
    .filter(Boolean)
    // Initials stay capitals: "Y.S.R KADAPA" reads "Y.S.R Kadapa", and the NTR district stays "NTR".
    .map((part) => (/^([A-Za-z]\.)+[A-Za-z]?$/.test(part) || keepCapitals.includes(part.toUpperCase()) ? part.toUpperCase() : `${part.charAt(0).toUpperCase()}${part.slice(1).toLowerCase()}`))
    .join(" ");
}

/* ---------------- Status helpers ---------------- */

export const STATUS_ORDER: StatusBucket[] = ["Normal", "Watch", "Stress", "Verify", "Low Confidence", "Insufficient Data"];

export const STATUS_META: Record<string, { className: string; color: string; label: string }> = {
  Normal: { className: "normal", color: "#5e9b6b", label: "Normal" },
  Watch: { className: "watch", color: "#d79b2e", label: "Watch" },
  Stress: { className: "stress", color: "#e07b39", label: "Stress" },
  Verify: { className: "verify", color: "#c65a46", label: "Verify" },
  "Low Confidence": { className: "low", color: "#7a6fa6", label: "Low Confidence" },
  "Insufficient Data": { className: "insufficient", color: "#98a2b3", label: "Insufficient Data" },
};

export function statusMeta(bucket?: string | null) {
  return STATUS_META[bucket ?? ""] ?? STATUS_META["Insufficient Data"];
}

export const AGREEMENT_META: Record<string, { className: string; label: string }> = {
  declining_despite_positive_climate_balance: { className: "strong", label: "Decline despite positive climate balance" },
  declining_without_positive_climate_balance: { className: "partial", label: "Decline without positive climate balance" },
  stable_or_recovering: { className: "agree", label: "Stable / recovering" },
  unknown: { className: "unknown", label: "Context agreement unknown" },
};

export function agreementMeta(value: string) {
  return AGREEMENT_META[value] ?? AGREEMENT_META.unknown;
}

export function confidenceClass(label: string) {
  const l = (label || "").toLowerCase();
  if (l.includes("verify")) return "verify";
  if (l.includes("low")) return "low";
  if (l.includes("high")) return "normal";
  return "watch";
}

export function wetnessLabel(percentile: number | null | undefined) {
  if (percentile === null || percentile === undefined) return "No data";
  if (percentile >= 90) return "Very Wet";
  if (percentile >= 70) return "Wet";
  if (percentile >= 30) return "Normal";
  if (percentile >= 10) return "Dry";
  return "Very Dry";
}

/** Wetness tier for percentile bars / assessment pills (infographic style). */
export function wetnessTier(percentile: number | null | undefined): {
  className: string;
  label: string;
  color: string;
} {
  if (percentile === null || percentile === undefined)
    return { className: "normal", label: "No data", color: "#98a2b3" };
  if (percentile >= 98) return { className: "extreme", label: "Extremely Wet", color: "#0f93a8" };
  if (percentile >= 90) return { className: "verywet", label: "Very Wet", color: "#1f8a8a" };
  if (percentile >= 70) return { className: "wet", label: "Wet", color: "#5e9b6b" };
  if (percentile >= 30) return { className: "normal", label: "Normal", color: "#8a97a8" };
  return { className: "dry", label: "Dry", color: "#d79b2e" };
}

export { formatPeriod } from "./formatPeriod";

/** Latest measured-observation period; other sources retain their own dates. */
export const latestObservationPeriod =
  datasetManifest.periods.latestObservationPeriod ?? "";

/** Water-balance status from a net mm/yr value — mirrors the pipeline thresholds. */
export function balanceStatusFor(mm: number | null | undefined): "Surplus" | "Balanced" | "Deficit" | "" {
  if (mm === null || mm === undefined) return "";
  if (mm >= 250) return "Surplus";
  if (mm >= 50) return "Balanced";
  return "Deficit";
}

export function balanceMeta(status: string | null | undefined): { label: string; color: string; className: string } {
  switch (status) {
    case "Surplus":
      return { label: "Surplus", color: "#5e9b6b", className: "surplus" };
    case "Balanced":
      return { label: "Balanced", color: "#1f8a8a", className: "balanced" };
    // The pipeline's "Deficit" is any balance under 50 mm/yr; most of those are still above zero.
    case "Deficit":
      return { label: "Low", color: "#c65a46", className: "deficit" };
    default:
      return { label: status || "No data", color: "#98a2b3", className: "none" };
  }
}

/* ---------------- Selectors ---------------- */

/** Priority mandals for action: stressed (deep/declining), worst first. */
export function verifyMandals() {
  return mandals
    .filter((m) => m.status_bucket === "Stress")
    .sort((a, b) => (b.estimate_mbgl ?? 0) - (a.estimate_mbgl ?? 0));
}

/** Review order: the clearest concern first, data gaps last (still listed). */
const REVIEW_ORDER: Record<string, number> = { Verify: 0, Stress: 1, Watch: 2, "Low Confidence": 3, "Insufficient Data": 4 };

export function watchlistMandals() {
  // Everything that is not a clean "Normal" agreement is reviewable in the watchlist.
  // Ordered by status, then the fastest measured deepening, then depth -- so the
  // list opens on mandals with evidence, not on ones with no readings at all.
  return mandals
    .filter((m) => m.status_bucket !== "Normal")
    .sort(
      (a, b) =>
        (REVIEW_ORDER[a.status_bucket] ?? 5) - (REVIEW_ORDER[b.status_bucket] ?? 5) ||
        (b.trend_m_per_yr ?? -Infinity) - (a.trend_m_per_yr ?? -Infinity) ||
        (b.median_groundwater_mbgl ?? -Infinity) - (a.median_groundwater_mbgl ?? -Infinity),
    );
}

export function selectedMandal(id?: string) {
  return mandals.find((mandal) => mandal.id === id) ?? mandals[0];
}

export function sampleForMandal(mandal: MandalGroundwaterView) {
  return satelliteSamples.find(
    (sample) =>
      sample.mandal_name.toLowerCase() === mandal.mandal_name.toLowerCase() &&
      sample.district_name.toLowerCase() === mandal.district_name.toLowerCase(),
  );
}

export const districts = Array.from(new Set(mandals.map((m) => m.district_name))).sort();

export type DistrictRollup = {
  district_name: string;
  mandal_count: number;
  seed_count: number;
  verify_count: number;
  normal_count: number;
  stress_count: number;
  avg_groundwater_percentile: number | null;
  avg_median_mbgl: number | null;
  avg_estimate_mbgl: number | null;
  avg_trend_m_per_yr: number | null;
  avg_water_balance_mm: number | null;
  deficit_count: number;
  worst_bucket: string;
  mandals: MandalGroundwaterView[];
};

function meanOf(nums: (number | null | undefined)[], digits = 2): number | null {
  const v = nums.filter((n): n is number => n !== null && n !== undefined);
  return v.length ? Math.round((v.reduce((a, b) => a + b, 0) / v.length) * 10 ** digits) / 10 ** digits : null;
}

const BUCKET_SEVERITY = ["Normal", "Watch", "Stress", "Low Confidence", "Verify", "Insufficient Data"];

export function districtRollups(): DistrictRollup[] {
  return districts
    .map((d) => {
      const rows = mandals.filter((m) => m.district_name === d);
      const gw = rows.map((r) => r.groundwater_percentile).filter((v): v is number => v !== null);
      const md = rows.map((r) => r.median_groundwater_mbgl).filter((v): v is number => v !== null);
      const wb = rows.map((r) => r.water_balance_mm).filter((v): v is number => v !== null && v !== undefined);
      const worst = rows.reduce((acc, r) => {
        return BUCKET_SEVERITY.indexOf(r.status_bucket) > BUCKET_SEVERITY.indexOf(acc) ? r.status_bucket : acc;
      }, "Normal");
      const realCount =
        districtGeometry.districts.find((x) => x.d.toUpperCase() === d.toUpperCase())?.mandal_count ?? rows.length;
      return {
        district_name: d,
        mandal_count: realCount,
        seed_count: rows.length,
        // Counts the Verify bucket, which is what the name says and what every
        // consumer already assumed: the irrigation tier escalates any district
        // holding one. It was reading a Stress count, which 386 of 670 mandals
        // carry, so the tier was saturated.
        verify_count: rows.filter((r) => r.status_bucket === "Verify").length,
        normal_count: rows.filter((r) => r.status_bucket === "Normal").length,
        stress_count: rows.filter((r) => r.status_bucket === "Stress").length,
        avg_groundwater_percentile: gw.length ? Math.round((gw.reduce((a, b) => a + b, 0) / gw.length) * 100) / 100 : null,
        avg_median_mbgl: md.length ? Math.round((md.reduce((a, b) => a + b, 0) / md.length) * 100) / 100 : null,
        avg_estimate_mbgl: meanOf(rows.map((r) => r.estimate_mbgl)),
        avg_trend_m_per_yr: meanOf(rows.map((r) => r.trend_m_per_yr)),
        avg_water_balance_mm: wb.length ? Math.round((wb.reduce((a, b) => a + b, 0) / wb.length) * 10) / 10 : null,
        deficit_count: rows.filter((r) => r.water_balance_status === "Deficit").length,
        worst_bucket: worst,
        mandals: rows,
      };
    })
    // Ordered by the stressed-mandal count, as it always was in practice: the
    // key this sorted on used to hold that number under the other name.
    .sort((a, b) => b.stress_count - a.stress_count);
}

/* ---------------- Status distribution (display, includes Insufficient Data) ---------------- */

export function statusDistribution() {
  const counts: Record<string, number> = {
    Normal: 0,
    Watch: 0,
    Stress: 0,
    Verify: 0,
    "Low Confidence": 0,
    "Insufficient Data": 0,
  };
  for (const m of mandals) counts[m.status_bucket] = (counts[m.status_bucket] ?? 0) + 1;
  return counts;
}

/* ---------------- Map projection ---------------- */

export const MAP_VIEW = (() => {
  const [minLon, minLat, maxLon, maxLat] = mapGeometry.bbox;
  const midLat = (minLat + maxLat) / 2;
  const cosLat = Math.cos((midLat * Math.PI) / 180);
  const lonSpan = (maxLon - minLon) * cosLat;
  const latSpan = maxLat - minLat;
  const pad = 16;
  const width = 1000;
  const inner = width - pad * 2;
  const height = Math.round((inner * (latSpan / lonSpan)) + pad * 2);
  function project(lon: number, lat: number): [number, number] {
    const x = pad + ((lon - minLon) * cosLat) / lonSpan * inner;
    const y = pad + ((maxLat - lat) / latSpan) * (height - pad * 2);
    return [Math.round(x * 100) / 100, Math.round(y * 100) / 100];
  }
  return { width, height, project, minLon, minLat, maxLon, maxLat };
})();

/** Points closer than this (MAP_VIEW units, under a pixel where the maps are drawn) to the
 *  last one kept are dropped. */
const PATH_TOLERANCE = 0.6;

/** One outline in MAP_VIEW units: a move, then relative steps at one decimal under a single
 *  implicit "l". Absolute two-decimal points, each with its own "L", made the State's 670
 *  mandals 770 KB of every page that drew them. */
export function ringToPath(ring: number[][]): string {
  if (!ring.length) return "";
  let head = "", lastX = 0, lastY = 0, keptX = NaN, keptY = NaN;
  const steps: string[] = [];
  ring.forEach(([lon, lat], i) => {
    const [x, y] = MAP_VIEW.project(lon, lat);
    if (i > 0 && i < ring.length - 1 && Math.hypot(x - keptX, y - keptY) < PATH_TOLERANCE) return;
    const rx = Math.round(x * 10) / 10, ry = Math.round(y * 10) / 10;
    if (i === 0) head = `M${rx} ${ry}`;
    else steps.push(`${+(rx - lastX).toFixed(1)} ${+(ry - lastY).toFixed(1)}`);
    lastX = rx; lastY = ry; keptX = x; keptY = y;
  });
  return `${head}${steps.length ? "l" + steps.join(" ") : ""}z`;
}

export function mandalToPath(rings: number[][][]): string {
  return rings.map(ringToPath).join("");
}

/** Normalize a mandal/district name for tolerant matching (mirrors the Python norm). */
function normName(s: string): string {
  return String(s)
    .toUpperCase()
    .replace(/\(.*?\)/g, " ")
    .replace(/\b(RURAL|URBAN|MANDAL|MUNICIPALITY|MPL|CORPORATION|TOWN)\b/g, " ")
    .replace(/[.\-]/g, " ")
    .replace(/&/g, " AND ")
    .replace(/[^A-Z0-9 ]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** normName with all spaces removed — collapses spacing variants like
 *  "REGIDI AMADALAVALASA" vs "REGIDIAMADALAVALASA", "PEDA BAYALU" vs "PEDABAYALU". */
function squashName(s: string): string {
  return normName(s).replace(/ /g, "");
}

/** Levenshtein similarity ratio in [0,1] — catches spelling drift like
 *  "BALIJIPETA"/"BALAJIPETA", "ANAPARTHY"/"ANAPARTHI". */
function simRatio(a: string, b: string): number {
  if (a === b) return 1;
  if (!a.length || !b.length) return 0;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return 1 - prev[b.length] / Math.max(a.length, b.length);
}

// Prebuilt indices (first wins): normalized name and space-squashed name.
const _mandalByNorm: Record<string, MandalGroundwaterView> = {};
const _mandalBySquash: Record<string, MandalGroundwaterView> = {};
const _squashKeys: string[] = [];
for (const m of mandals) {
  const k = normName(m.mandal_name);
  if (!(k in _mandalByNorm)) _mandalByNorm[k] = m;
  const s = squashName(m.mandal_name);
  if (!(s in _mandalBySquash)) {
    _mandalBySquash[s] = m;
    _squashKeys.push(s);
  }
}

// Memoize geometry->record matches; mandalByMapKey runs per-polygon per-render.
const _mapKeyCache = new Map<string, MandalGroundwaterView | undefined>();

/** Join a map-geometry mandal (UPPERCASE d/m) to its dataset record, tolerant of
 *  spelling differences: exact (district+mandal) → normalized name → space-squashed
 *  → fuzzy (Levenshtein ≥ 0.86). Recovers ~45 mandals whose public-boundary spelling
 *  drifts from the APWRIMS dataset (e.g. AP's 2022 district reorganization). */
export function mandalByMapKey(district: string, mandal: string) {
  const cacheKey = `${district}|${mandal}`;
  if (_mapKeyCache.has(cacheKey)) return _mapKeyCache.get(cacheKey);

  const exact = mandals.find(
    (m) =>
      m.district_name.toUpperCase() === district.toUpperCase() &&
      m.mandal_name.toUpperCase() === mandal.toUpperCase(),
  );
  let rec = exact ?? _mandalByNorm[normName(mandal)] ?? _mandalBySquash[squashName(mandal)];

  if (!rec) {
    const target = squashName(mandal);
    let best: MandalGroundwaterView | undefined;
    let bestScore = 0;
    for (const key of _squashKeys) {
      if (Math.abs(key.length - target.length) > 2) continue;
      const score = simRatio(target, key);
      if (score > bestScore) {
        bestScore = score;
        best = _mandalBySquash[key];
      }
    }
    if (best && bestScore >= 0.86) rec = best;
  }

  _mapKeyCache.set(cacheKey, rec);
  return rec;
}

/* ===================== Long depth history & the monsoon cycle =====================
   The full measured record: 632 mandals, a median of 141 monthly readings each.
   Until now only a ~140px sparkline of it reached the screen. */

export type DepthPoint = { period: string; value: number };

/* The full measured record, straight from the active observation series — which
   is keyed by mandal id and current to the latest refresh. (An older
   slug-keyed mandal_depth_series.json also exists; it is legacy, two months
   behind, and guarded against by the integrity tests.) */
export function depthSeriesFor(view: { id: string }): DepthPoint[] {
  const observations = observationSeries[view.id]?.observations ?? [];
  return observations
    .filter((o) => o.value !== null && o.value !== undefined)
    .map((o) => ({ period: o.period, value: Number(o.value) }));
}

/* The south-west monsoon runs June–September. In Indian groundwater practice the
   pre-monsoon low against the post-monsoon recovery IS the assessment: it is how
   CGWB reports, and it separates seasonal drawdown from genuine depletion. */
export const MONSOON_START_MONTH = 6;
export const MONSOON_END_MONTH = 9;

export function isMonsoonMonth(period: string): boolean {
  const month = Number(period.slice(5, 7));
  return month >= MONSOON_START_MONTH && month <= MONSOON_END_MONTH;
}

export type SeasonalYear = {
  year: number;
  /* Pre-monsoon: the May reading — the annual low point before recharge. */
  preMonsoon: number | null;
  /* Post-monsoon: the November reading — the level after the monsoon has soaked in. */
  postMonsoon: number | null;
  /* Metres of recovery. Depth is measured downward, so a shallower post-monsoon
     level (a smaller number) is a positive recharge figure. */
  rechargeM: number | null;
};

const PRE_MONSOON_MONTH = "05";
const POST_MONSOON_MONTH = "11";

export function seasonalCycle(series: DepthPoint[]): SeasonalYear[] {
  const byPeriod = new Map(series.map((p) => [p.period, p.value]));
  const years = [...new Set(series.map((p) => Number(p.period.slice(0, 4))))].sort();
  return years.map((year) => {
    const pre = byPeriod.get(`${year}-${PRE_MONSOON_MONTH}`) ?? null;
    const post = byPeriod.get(`${year}-${POST_MONSOON_MONTH}`) ?? null;
    return {
      year,
      preMonsoon: pre,
      postMonsoon: post,
      rechargeM: pre !== null && post !== null ? Math.round((pre - post) * 100) / 100 : null,
    };
  });
}

/* Median recharge across the years that have both readings — a mandal's typical
   monsoon response, which is what makes a single weak year legible as unusual. */
export function medianRecharge(cycle: SeasonalYear[]): number | null {
  const values = cycle.map((y) => y.rechargeM).filter((v): v is number => v !== null).sort((a, b) => a - b);
  if (!values.length) return null;
  const mid = Math.floor(values.length / 2);
  const median = values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2;
  return Math.round(median * 100) / 100;
}

export const EXTRACTION_CATEGORY_META: Record<
  NonNullable<MandalGroundwaterView["extraction_category"]>,
  { label: string; color: string; note: string }
> = {
  safe: { label: "Safe", color: "#2f7d5d", note: "Extraction below 70% of the annually replenishable resource." },
  semi_critical: { label: "Semi-critical", color: "#c9a227", note: "Extraction between 70% and 90%." },
  critical: { label: "Critical", color: "#d97b2b", note: "Extraction between 90% and 100%." },
  over_exploited: { label: "Over-exploited", color: "#c1462f", note: "Extraction exceeds annual recharge." },
};

/* ===================== District depth history & decline =====================
   Small multiples only work on a shared scale, so these series are built to be
   compared with one another: one median depth per district per month, from the
   same measured observations the per-mandal hydrograph draws. */

export type DistrictSeries = {
  district_name: string;
  points: DepthPoint[];
  /** Metres per year from an ordinary least-squares fit. Positive = deepening. */
  trendMPerYear: number | null;
  latest: number | null;
};

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/* Least-squares slope in metres per year. Reported only with enough span to
   mean anything — a slope fitted through a handful of months is noise. */
const MIN_MONTHS_FOR_TREND = 36;

export function depthTrendMPerYear(points: DepthPoint[]): number | null {
  if (points.length < MIN_MONTHS_FOR_TREND) return null;
  const t = points.map((p) => Number(p.period.slice(0, 4)) + (Number(p.period.slice(5, 7)) - 1) / 12);
  const y = points.map((p) => p.value);
  const n = t.length;
  const meanT = t.reduce((a, b) => a + b, 0) / n;
  const meanY = y.reduce((a, b) => a + b, 0) / n;
  let num = 0;
  let den = 0;
  for (let i = 0; i < n; i++) {
    num += (t[i] - meanT) * (y[i] - meanY);
    den += (t[i] - meanT) ** 2;
  }
  if (den === 0) return null;
  return Math.round((num / den) * 1000) / 1000;
}

let _districtSeriesCache: DistrictSeries[] | null = null;

/** One series per district, sorted steepest-deepening first. */
export function districtSeries(): DistrictSeries[] {
  if (_districtSeriesCache) return _districtSeriesCache;

  const result = districts.map((district) => {
    const byPeriod = new Map<string, number[]>();
    for (const m of mandals) {
      if (m.district_name !== district) continue;
      for (const p of depthSeriesFor(m)) {
        const bucket = byPeriod.get(p.period);
        if (bucket) bucket.push(p.value);
        else byPeriod.set(p.period, [p.value]);
      }
    }
    const points = [...byPeriod.entries()]
      .map(([period, values]) => ({ period, value: Math.round(median(values) * 100) / 100 }))
      .sort((a, b) => a.period.localeCompare(b.period));

    return {
      district_name: district,
      points,
      trendMPerYear: depthTrendMPerYear(points),
      latest: points.length ? points[points.length - 1].value : null,
    };
  });

  // Steepest deepening first: the districts that need attention lead the grid.
  result.sort((a, b) => (b.trendMPerYear ?? -Infinity) - (a.trendMPerYear ?? -Infinity));
  _districtSeriesCache = result;
  return result;
}
