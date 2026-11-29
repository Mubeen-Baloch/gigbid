import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const REVIEWER = { email: "reviewer@gigbid.dev", password: "review-gigbid-2026" };

export async function login(page: Page, who = REVIEWER) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password").fill(who.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/(inbox|onboarding)/);
}

async function token(request: APIRequestContext) {
  const r = await request.post("/api/auth/login", { data: REVIEWER });
  return (await r.json()).token as string;
}

/** Ask GigBid to draft a proposal for a dev-set job and wait until it is waiting for approval. */
export async function draftFor(request: APIRequestContext, jobId: string) {
  const t = await token(request);
  const h = { Authorization: `Bearer ${t}` };
  await request.post(`/api/jobs/${jobId}/analyze?force=true`, { headers: h });
  await expect.poll(async () => (await request.get(`/api/proposals/${jobId}`, { headers: h })).status(), { timeout: 40_000 }).toBe(200);
  return h;
}
