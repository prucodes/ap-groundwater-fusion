import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import enso from "../data/enso_outlook.json";
import sensors from "../data/gw_sensors.json";
import { districts } from "../lib/data";
import { districtSlug } from "../lib/districtSlug";

test("every district offered in search has a matching sheet", async ({ request }) => {
  const manifest = await (await request.get("/districts/sheets.json")).json() as { route: string }[];
  const sheets = manifest.filter(row => row.route.endsWith("/sheet")).map(row => row.route);
  expect(districts.map(name => `districts/${districtSlug(name)}/sheet`).sort()).toEqual(sheets.sort());
});

test("search finds watches, the weekly page and district sheets by keyboard", async ({ page }) => {
  await page.goto("/settings/");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const input = page.getByRole("combobox", { name: "Find a page or place" });
  await expect(input).toBeFocused();
  for (const name of ["Monsoon Watch", "Drought Watch", "This Week", "Weekly digest", "Constituencies"]) {
    await input.fill(name);
    await expect(page.getByRole("option").first()).toContainText(name);
    if (name === "Weekly digest") await expect(page.getByRole("option", { name: /Weekly digest/i })).toHaveCount(1);
  }
  await input.fill("Kurnool district");
  await expect(page.getByRole("option").first()).toContainText("District sheet");
  await input.press("Enter");
  await expect(page).toHaveURL(/\/districts\/kurnool\/sheet\/$/);
  await page.keyboard.press("Control+k");
  await input.fill("monsoon watch");
  await input.press("Enter");
  await expect(page).toHaveURL(/\/monsoon\/$/);
});

test("phone search and navigation work after collapsing the desktop sidebar", async ({ page }) => {
  await page.goto("/methodology/");
  const evidence = page.getByRole("button", { name: "Evidence & tools" });
  await evidence.click();
  await expect(evidence).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(page.locator("#app-sidebar")).toHaveJSProperty("inert", true);
  const trigger = page.getByRole("button", { name: "Open navigation menu" });
  await trigger.click();
  await expect(page.locator(".sidebar .navLabel").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.getByRole("button", { name: "Search pages and places" }).click();
  const input = page.getByRole("combobox", { name: "Find a page or place" });
  await input.fill("no-place-with-this-name");
  await expect(page.getByText(/No matches/)).toBeVisible();
  await input.fill("giddalur");
  await input.press("Enter");
  await expect(page).toHaveURL(/\/mandals\/.*giddalur/);
  await expect(page.locator("body")).not.toHaveCSS("overflow", "hidden");
});

test("the source ledger distinguishes retained assessments from a new download", async ({ page }) => {
  await page.goto("/readiness/#sources");
  const field = JSON.parse(readFileSync("../data/refresh_receipts/field_signals.json", "utf8"));
  const ledger = page.locator("#sources");
  await expect(ledger).toContainText(sensors.latestReading.slice(0, 10));
  const row = ledger.locator("article").filter({ hasText: "Groundwater assessment (INGRES)" });
  await expect(row).toHaveAttribute("data-status", field.sections.assessment.status);
  if (field.sections.assessment.status === "retained") {
    await expect(row).toContainText("Previous data retained");
    await row.locator("summary").click();
    await expect(row.locator("p")).toContainText("failed");
  }
});

test("Rabi and digest pair the forecast probability with its actual period", async ({ page }) => {
  const period = enso.probabilities.find(p => p.season === "OND") ?? enso.probabilities[0];
  for (const path of ["/rabi/", "/digest/"]) {
    await page.goto(path);
    const block = page.getByText(`El Niño, ${period.label}`, { exact: true }).locator("..");
    await expect(block).toContainText(`${Math.round(period.elNino)}%`);
  }
});

test("model lab controls fit without horizontal scrolling on small phones", async ({ page }) => {
  for (const width of [320, 375, 390, 768]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/living-water-table/");
    await expect(page.getByRole("heading", { name: "Model Evidence Lab" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  }
});

test("maps, the garden and A4 previews fit a 320px phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  for (const path of ["/", "/map/", "/garden/", "/field-check/sheet/", "/summer/brief/", "/districts/kurnool/sheet/te/"]) {
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(1);
  }
});

test("the desktop sidebar leaves room for sheets, tables and lab controls", async ({ page }) => {
  for (const path of ["/constituencies/120/", "/living-water-table/", "/brief/", "/districts/kurnool/sheet/te/", "/field-check/sheet/", "/summer/brief/"]) {
    await page.goto(path + "?theme=dark");
    if (path === "/living-water-table/") {
      await expect(page.getByRole("region", { name: "Keyboard mandal selection" }).locator("select option").nth(1)).toBeAttached();
    }
    await page.evaluate(() => document.fonts.ready);
    for (const width of [881, 1024, 375]) {
      await page.setViewportSize({ width, height: 850 });
      await expect.poll(() => page.evaluate(() => Math.max(
        document.documentElement.scrollWidth - innerWidth,
        ...Array.from(document.querySelectorAll(".sheetPreview"), el => el.scrollWidth - el.clientWidth),
      )), { message: path + " at " + width }).toBeLessThanOrEqual(1);
    }
  }
});

test("expired targets never appear as outlooks in mandal views or field sheets", async () => {
  const { groundwaterRecords, mandals, datasetManifest } = await import("../lib/data");
  const { fieldCheckRows } = await import("../lib/fieldCheck");
  const { holdOutlook } = await import("../lib/forecastReliability");
  const month = datasetManifest.periods.uiGenerationTimestamp.slice(0, 7);
  for (const [i, record] of groundwaterRecords.entries()) {
    const f = record.forecast;
    const active = f && !record.assessment.depthReviewPeriod && f.releaseStatus === "released" && f.targetDate > month
      && f.targetDate > f.issueDate.slice(0, 7) && f.targetDate > (record.observation?.observationPeriod ?? "");
    const view = mandals[i];
    const hold = !!active && holdOutlook(view.id, view.display_mbgl, f.originPeriod);
    expect(view.forecast_withheld).toBe(hold);
    expect(view.forecast_mbgl).toBe(active && !hold ? f.value : null);
    expect(view.forecast_target_period).toBe(active && !hold ? f.targetDate : null);
  }
  expect(fieldCheckRows().every(row => !row.forecastMonth || row.forecastMonth > month)).toBeTruthy();
});

test("the forecast record separates prior versions and reports large misses", async ({ page }) => {
  const ledger = JSON.parse(readFileSync("data/forecast_ledger.json", "utf8"));
  await page.goto("/methodology/#forecast-ledger");
  const record = page.getByTestId("forecast-ledger");
  await expect(record).toBeVisible();
  if (!ledger.byVersion[ledger.latestModel]?.scored) {
    await expect(record).toContainText("current version has no scored forecasts yet");
    await expect(page.getByTestId("track-ledger")).toHaveAttribute("data-verdict", "pending");
  }
  if (ledger.scored?.forecasts >= 100) {
    await expect(record.getByTestId("forecast-accuracy")).toContainText(ledger.scored.overFiveMetres + " missed by more than 5 m");
  }
});

test("a reader can inspect the comparable errors by mandal, depth and issue lead", async ({ page }) => {
  const monitor = JSON.parse(readFileSync("data/forecast_monitor.json", "utf8"));
  await page.setViewportSize({ width: 320, height: 815 });
  await page.goto("/methodology/#forecast-ledger");
  const local = page.getByTestId("forecast-results");
  await expect(local).toBeVisible();
  const choose = local.getByLabel("Group by");
  await choose.selectOption("Mandal");
  await expect(local.getByRole("combobox", { name: "Mandal", exact: true })).toBeVisible();
  await expect(local).toContainText(/comparison/);
  await choose.selectOption("Starting depth");
  await local.getByRole("combobox", { name: "Starting depth", exact: true }).selectOption({ label: "20 m or deeper" });
  await expect(local).toContainText(monitor.published.depth["20plus"].mae.toFixed(2) + " m");
  await choose.selectOption("Model version");
  const versions = JSON.parse(readFileSync("data/forecast_ledger.json", "utf8"));
  const latest = versions.latestModel;
  await local.getByRole("combobox", { name: "Model version", exact: true })
    .selectOption({ label: latest.replace(/^phase0-forecast-3m-/, "v") });
  const checked = versions.byVersion[latest].scored;
  await expect(local).toContainText(checked ? checked.maeM.toFixed(2) + " m" : "No comparable measurements");
  await choose.selectOption("Lead time");
  await expect(local).toContainText("first day of the target month");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await page.goto("/methodology/#depth-trial");
  await expect(page.getByTestId("depth-trial")).toBeVisible();
  await page.goto("/readiness/#sources");
  const dates = JSON.parse(readFileSync("data/dataset_manifest.json", "utf8")).periods;
  if (dates.graceValidPeriod) await expect(page.locator("#sources")).toContainText(dates.graceValidPeriod);
});
