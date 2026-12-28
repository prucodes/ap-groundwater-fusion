import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import context from "../data/nwdp_context.json";

const entries = Object.entries(context.mandals);
const [id, info] = entries.find(([key]) => key.includes("-rajanagaram-"))!;
const [empty] = entries.find(([, m]) => !m.months)!;

for (const width of [375, 1440]) {
  test(`historical wells and CWC mapping remain separate at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 950 });
    await page.goto(`/mandals/${id}/#wells-and-canals`);
    const panel = page.locator("#wells-and-canals");
    await expect(panel).toHaveJSProperty("open", true);
    await expect(panel).toContainText("Actual irrigated area and field deliveries remain unknown");
    await expect(panel.getByRole("img", { name: /Mandal outline/ })).toBeVisible();
    await expect(panel.getByRole("img", { name: /Mandal outline/ }).locator("path").nth(2)).toHaveAttribute("d", /^M/);
    const slider = panel.getByRole("slider");
    const latest = await slider.inputValue();
    await slider.press("ArrowLeft");
    await expect(slider).not.toHaveValue(latest);
    await slider.press("Home");
    await expect(slider).toHaveValue((await slider.getAttribute("min"))!);
    const download = page.waitForEvent("download");
    await panel.getByRole("button", { name: /Download .* months/ }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(id + "-well-history.csv");
    const csv = await readFile(await file.path(), "utf8");
    expect(csv).toContain("month,median_depth_m_below_ground,locations");
    expect(csv).not.toContain("2025-01,");
    expect(csv.trim().split("\n").filter(s => /^\d{4}-\d\d,/.test(s))).toHaveLength(info.months);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await panel.screenshot({ path: testInfo.outputPath("archive-" + width + ".png"), animations: "disabled" });
    await panel.getByRole("link", { name: "See validation" }).click();
    await expect(page.locator("#archive-check")).toHaveJSProperty("open", true);
    await expect(page.locator("#archive-check")).toContainText("may share wells");
  });
}

test("areas without a verified history never show a zero depth", async ({ page }) => {
  await page.goto(`/mandals/${empty}/#wells-and-canals`);
  const panel = page.locator("#wells-and-canals");
  await expect(panel).toContainText("No readings passed");
  await expect(panel.getByRole("slider")).toHaveCount(0);
  await expect(panel.getByRole("button")).toHaveCount(0);
});
