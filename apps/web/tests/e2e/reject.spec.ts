import { expect, test } from "@playwright/test";
import { draftFor, login } from "./helpers";

test("reject a proposal with a reason; it shows in analytics", async ({ page, request }) => {
  await draftFor(request, "dev-ai_ml_engineer-003");
  await login(page);
  await page.goto("/studio/dev-ai_ml_engineer-003");
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Reject draft" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Price is wrong" }).click();
  await dialog.getByRole("button", { name: "Reject draft" }).click();
  await expect(page.getByText("Status: Rejected")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Analytics", exact: true }).click();
  await expect(page.getByText("price is wrong")).toBeVisible({ timeout: 20_000 });
});
