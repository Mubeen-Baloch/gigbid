import { defineConfig, devices } from "@playwright/test";

const port = Number(process.env.E2E_PORT ?? 8077);
const tmp = process.env.E2E_TMP ?? "/tmp/gigbid-e2e";

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL: `http://localhost:${port}`,
    trace: "retain-on-failure",
    launchOptions: process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH, args: ["--no-sandbox"] } : {},
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
  webServer: {
    // API + built web app + in-process MCP servers + GigSim, on the offline `fake` model profile
    command: `rm -rf ${tmp} && mkdir -p ${tmp} && cd ../.. && PYTHONPATH=. PORT=${port} DATABASE_URL=sqlite+aiosqlite:///${tmp}/gigbid.sqlite CHECKPOINT_URL=sqlite:///${tmp}/ckpt.sqlite PORTFOLIO_STORE=${tmp}/portfolio GIGSIM_DB=${tmp}/gigsim.sqlite GIGSIM_ERROR_RATE=0 GIGSIM_START_OFFSET_HOURS=240 SCOUT_MAX_JOBS=4 ${process.env.PYTHON_ENV ?? ""} ./scripts/dev_single.sh`,
    url: `http://localhost:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
