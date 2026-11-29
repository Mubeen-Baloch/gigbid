import { expect, test } from "@playwright/test";

test("a new freelancer signs up, picks a portfolio and lands on a filled inbox", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: /Create an account/ }).click();
  await page.getByLabel("Email").fill(`new-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("a-strong-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/onboarding/);
  await page.getByLabel(/Full-stack web developer/).check();
  await page.getByLabel("Lowest hourly rate ($)").fill("30");
  await page.getByLabel("Weekly Connects budget").fill("60");
  await page.getByRole("button", { name: "Start finding jobs" }).click();
  await expect(page).toHaveURL(/inbox/);
  await expect(page.getByTestId("job-row").first()).toBeVisible({ timeout: 40_000 });
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Settings", exact: true }).click();
  await expect(page.getByLabel("Weekly Connects budget")).toHaveValue("60");
});
