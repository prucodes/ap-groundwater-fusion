import { expect, test } from "@playwright/test";
import { latestObservationPeriod, mandals, observationSeries } from "../lib/data";
import { monthlyCheck } from "../lib/monthlyCheck";

test("the monthly check pairs the same months and excludes mismatches, missing history and held readings", () => {
  const row = { id: "a", display_basis: "measured" as const, display_mbgl: 22, latest_observation_period: "2027-01", estimate_mbgl: 21, estimate_period: "2027-01" };
  const previous = { period: "2026-12", value: 20 };
  const archive = { a: { observations: [previous] } };
  const result = monthlyCheck("2027-01", [row], archive);
  expect(result).toMatchObject({ count: 1, close: 1, prior: "2026-12", deep: 1, deepMae: 1, mae: 1, carryMae: 2 });
  for (const patch of [{ estimate_period: "2026-12" }, { latest_observation_period: "2026-12" },
    { depth_review_period: "2027-01" }, { estimate_mbgl: null }, { display_mbgl: null }, { display_basis: "modelled" as const }]) {
    expect(monthlyCheck("2027-01", [{ ...row, ...patch }], archive)).toBeNull();
  }
  for (const observations of [[], [previous, previous], [{ ...previous, period: "2026-11" }]]) {
    expect(monthlyCheck("2027-01", [row], { a: { observations } })).toBeNull();
  }
});

test("the track record separates this edition's estimates from forecast scores", async ({ page }) => {
  const result = monthlyCheck(latestObservationPeriod, mandals, observationSeries);
  await page.goto("/methodology/#track-record");
  if (!result) return expect(page.getByTestId("latest-month-check")).toHaveCount(0);
  await expect(page.getByTestId("latest-month-check")).toContainText(`${result.close} of ${result.count}`);
  await page.getByTestId("track-nowcast").locator("summary").click();
  const paired = page.getByTestId("monthly-comparison");
  await expect(paired).toBeVisible();
  for (const error of [result.mae, result.carryMae, result.deepMae]) {
    if (error != null) await expect(paired).toContainText(error.toFixed(2) + " m");
  }
});

test("mandal readings lead, estimates share their month and search names the district", async ({ page }) => {
  const faults: string[] = [];
  page.on("pageerror", error => faults.push(error.message));
  const m = mandals.find(x => x.obs_model_gap_m != null && x.forecast_mbgl != null && x.observation_month_count >= 6)!;
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(`/mandals/${m.id}/`);
  const panel = page.getByTestId("mandal-levels");
  await expect(panel).toBeInViewport();
  await expect(panel).toContainText("Monthly reading");
  await expect(panel).toContainText("Model estimate");
  const marker = page.getByTestId("monthly-estimate").first();
  await expect(marker).toHaveAttribute("data-period", m.latest_observation_period);
  const offset = await marker.evaluate(g => {
    const point = g.querySelector("circle")!;
    const trace = g.closest("svg")!.querySelector("polyline")!;
    return +point.getAttribute("cx")! - trace.points.getItem(trace.points.numberOfItems - 1).x;
  });
  expect(Math.abs(offset)).toBeLessThan(.1);
  await page.getByText("Change mandal", { exact: true }).click();
  const box = page.getByRole("searchbox", { name: "Mandal or district" });
  const other = mandals.find(x => x.id !== m.id)!;
  await box.fill(other.mandal_name);
  await expect(page.locator(`details a[href*="/mandals/${other.id}"]`)).toBeVisible();
  await box.press("Escape");
  await expect(box).not.toBeVisible();
  expect(faults).toEqual([]);
});

test("a withheld or missing forecast stays out of the local summary", async ({ page }) => {
  const cases = [mandals.find(m => m.forecast_withheld), mandals.find(m => m.estimate_period && m.estimate_period !== m.latest_observation_period),
    mandals.find(m => m.display_mbgl == null), mandals.find(m => m.estimate_mbgl == null && m.display_mbgl != null)];
  for (const m of cases) {
    if (!m) continue;
    await page.goto(`/mandals/${m.id}/`);
    const levels = page.getByTestId("mandal-levels");
    if (m.forecast_mbgl == null) await expect(levels.locator("dl > div").last()).toContainText(m.forecast_withheld ? "Withheld" : "Unavailable");
    if (m.estimate_period && m.estimate_period !== m.latest_observation_period) {
      expect(m.obs_model_gap_m).toBeNull();
      await expect(levels).toContainText("Different months");
    }
    if (m.display_mbgl == null) await expect(levels).toContainText("No monthly record");
  }
});

test("the share preview and both actions have their own space at narrow widths", async ({ page }) => {
  await page.goto("/mandals/ap-temp-mandal-markapuram-giddalur-371/");
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const preview = page.getByRole("button", { name: "Enlarge picture" });
    await expect(page.getByTestId("share-card-preview")).toBeVisible();
    const image = (await preview.boundingBox())!;
    for (const id of ["share-card-send", "share-card-save"]) {
      const action = (await page.getByTestId(id).boundingBox())!;
      expect(image.y + image.height).toBeLessThanOrEqual(action.y);
    }
    await preview.click();
    await expect(page.getByRole("button", { name: "Reduce picture" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
    await page.getByRole("button", { name: "Reduce picture" }).click();
  }
});

test("long mandal names stay inside the reading card on a narrow phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const slug of ["polavaram-vararamachandrapuram-119", "prakasam-janakavarampanguluru-349"]) {
    await page.goto(`/mandals/ap-temp-mandal-${slug}/`);
    const title = page.locator(".detailTitle h2");
    await expect(title).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const box = (await title.boundingBox())!;
    const card = (await page.getByTestId("mandal-levels").boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(card.x + card.width + 1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  }
});
