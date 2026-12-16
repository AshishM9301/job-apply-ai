import { defineConfig, devices } from "@playwright/test";

const BASE_URL = "http://127.0.0.1:3100";
// Per-run artifacts: set APPLYSMART_E2E_OUTPUT to an absolute path outside the
// repository so failures remain attributable between consecutive runs.
const OUTPUT_DIR = process.env.APPLYSMART_E2E_OUTPUT ?? "test-results";

export default defineConfig({
  testDir: "./e2e",
  // All tests share one Next.js dev server and two of them assert on the same
  // tRPC-driven status line. Running them concurrently on a cold server made
  // the 5 s expect timeout flaky (RV5-SF-001), so run serially.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: "list",
  outputDir: OUTPUT_DIR,
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "pnpm exec next dev -H 127.0.0.1 -p 3100",
    url: BASE_URL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
