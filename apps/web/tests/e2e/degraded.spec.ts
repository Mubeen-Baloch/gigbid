import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("degraded mode: when the marketplace is down the UI says so @mobile", async ({ page }) => {
  await page.route("**/api/health/marketplace", (route) =>
    route.fulfill({ json: { ok: true, profile: "fake", mode: "gigsim", marketplace: { ok: false, error: "marketplace unavailable: connection refused" } } }));
  await login(page);
  await expect(page.getByTestId("degraded-banner")).toContainText("Marketplace unavailable");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Pipeline", exact: true }).click();
  await expect(page.getByTestId("degraded-banner")).toBeVisible();
});
