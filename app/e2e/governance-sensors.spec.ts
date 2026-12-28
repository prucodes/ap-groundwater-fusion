import { expect, test } from "@playwright/test";
import { mandalByMapKey, mapGeometry } from "../lib/data";
import { sensors } from "../lib/sensors";

test("This Week opens on today's sensors, each against itself a year ago", async ({ page }) => {
  await page.goto("/changes/");
  const pulse = page.getByTestId("sensor-pulse");
  await expect(pulse).toContainText(`of ${sensors.state.compared.toLocaleString("en-IN")}`);
  await expect(pulse).toContainText("Fallen furthest since a year ago");
  await expect(pulse).toContainText("not official data");
  expect(await pulse.locator("circle").count()).toBeGreaterThan(800);
});

test("a mandal page lists its own sensors today, each against itself a year ago", async ({ page }) => {
  // A fixed mandal may have no station inside the 48 hour freshness window.
  const marked = new Set(sensors.quality.reviews.map(x => x.station));
  const stations = sensors.stations.map((s, i) => ({ s, marked: marked.has(i) }))
    .filter(({ s }) => s[8] !== null && s[6] !== null && s[7] !== null && Number(s[7]) <= sensors.activeHours)
    .sort((a, b) => Number(b.marked) - Number(a.marked));
  const { s, marked: needsReview } = stations.find(({ s }) => {
    const shape = mapGeometry.mandals[Number(s[8])];
    return mandalByMapKey(shape.d, shape.m);
  })!;
  const shape = mapGeometry.mandals[Number(s[8])];
  const mandal = mandalByMapKey(shape.d, shape.m)!;
  await page.goto(`/mandals/${mandal.id}/`);
  const card = page.getByTestId("mandal-sensors");
  await expect(card).toContainText(/from the \d+ sensors in this mandal|from the sensor in this mandal/);
  await expect(card).toContainText(/than a year ago|level with a year ago/);
  await expect(card).toContainText("not official data");
  const row = card.locator("li").filter({ hasText: String(s[0]).replace(/_gw$|\(GW\)$/i, "").replace(/_/g, " ") });
  await expect(row.first()).toContainText(Number(s[5]).toFixed(1) + " m");
  if (needsReview) await expect(row.getByTestId("sensor-review").first()).toBeVisible();
});

test("sensor checks keep review cases out of the largest falls", async ({ page }) => {
  await page.goto("/changes/");
  const checks = page.getByTestId("sensor-checks");
  await expect(checks).toContainText(`${sensors.quality.held} held out · ${sensors.quality.review} for review`);
  await checks.locator("summary").click();
  await expect(checks.getByText(/A flag alone/)).toBeVisible();
  const map = page.getByTestId("sensor-pulse");
  const flags = sensors.quality.reviews.filter(r => sensors.stations[r.station][6] !== null);
  await expect(map.locator("circle[data-review]")).toHaveCount(flags.length);
  await expect(map.locator("circle[data-pair][data-review]")).toHaveCount(0);
});

test("mandals with only stale sensors do not show today's readings", async ({ page }) => {
  const live = new Set(sensors.mandals.map(row => row[0]));
  const old = sensors.stations.find(s => s[8] !== null && !live.has(s[8]) && Number(s[7]) > sensors.activeHours);
  if (!old) return;
  const shape = mapGeometry.mandals[Number(old[8])];
  const mandal = mandalByMapKey(shape.d, shape.m);
  if (!mandal) return;
  await page.goto(`/mandals/${mandal.id}/`);
  await expect(page.locator("main").first()).toBeVisible();
  await expect(page.getByTestId("mandal-sensors")).toHaveCount(0);
});
