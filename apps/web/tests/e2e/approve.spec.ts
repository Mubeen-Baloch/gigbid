import { expect, test } from "@playwright/test";
import { draftFor, login } from "./helpers";

test("approve a proposal: evidence on hover, dry-run preview, submitted once", async ({ page, request }) => {
  const h = await draftFor(request, "dev-ai_ml_engineer-001");
  await login(page);
  await page.goto("/studio/dev-ai_ml_engineer-001");
  const claim = page.locator("[data-testid=claim][data-status=supported]").first();
  await claim.hover();
  await expect(page.getByRole("tooltip")).toContainText("Supported by");
  await page.getByRole("button", { name: "Preview exactly what will be sent" }).click();
  await expect(page.getByTestId("dry-run")).toContainText("You need");
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: /Approve and submit/ }).click();
  await expect(page).toHaveURL(/jobs\/dev-ai_ml_engineer-001/);
  await expect(page.getByText("Status: Submitted")).toBeVisible({ timeout: 30_000 });
  const again = await request.post("/api/proposals/dev-ai_ml_engineer-001/decision", { headers: h, data: { action: "approve" } });
  expect(again.status()).toBe(409);
});
