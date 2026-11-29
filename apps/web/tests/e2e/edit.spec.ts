import { expect, test } from "@playwright/test";
import { draftFor, login } from "./helpers";

test("edit a draft: contact details are stripped and the new version waits for approval", async ({ page, request }) => {
  await draftFor(request, "dev-ai_ml_engineer-005");
  await login(page);
  await page.goto("/studio/dev-ai_ml_engineer-005");
  await page.getByRole("button", { name: "Edit text" }).click();
  const editor = page.getByTestId("editor");
  await editor.fill((await editor.inputValue()) + " Email me at me@example.com to move faster.");
  await page.getByRole("button", { name: "Save edit and re-check" }).click();
  await expect(page.getByText("version 2, edited by you")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("letter")).not.toContainText("me@example.com");
  await expect(page.getByText(/Off-platform contact/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Approve and submit/ })).toBeEnabled();
});
