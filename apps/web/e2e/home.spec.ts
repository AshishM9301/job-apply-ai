import { test, expect, type Page } from "@playwright/test";

const ORIGIN = "http://127.0.0.1:3100";

/** Cold `next dev` compiles the tRPC health route on first use. Wait for that
 * specific response instead of a fixed UI duration (RV61-SUG-001 attribution). */
function waitForHealthResponse(page: Page) {
  return page.waitForResponse(
    (response) =>
      response.url().includes("/api/trpc/") &&
      response.url().includes("health") &&
      response.ok(),
    { timeout: 60_000 },
  );
}

test("home page loads with a visible heading and no console errors", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(message.text());
    }
  });

  const health = waitForHealthResponse(page);
  await page.goto("/");
  await health;
  await expect(
    page.getByRole("heading", { level: 1, name: "ApplySmart" }),
  ).toBeVisible();
  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByText(/service status: ok/i)).toBeVisible();

  expect(consoleErrors).toEqual([]);
});

test("keyboard: Tab focuses the skip link and Enter moves focus to main", async ({
  page,
}) => {
  await page.goto("/");

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});

test("/health returns 200 JSON with only public fields", async ({ request }) => {
  const response = await request.get("/health");

  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toBe("no-store");
  const body = await response.json();
  expect(Object.keys(body).sort()).toEqual(["service", "status", "version"]);
  expect(body.status).toBe("ok");
  expect(body.service).toBe("web");
});

test("security headers are present and X-Powered-By is absent", async ({
  request,
}) => {
  const response = await request.get("/");
  const headers = response.headers();

  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["permissions-policy"]).toBe(
    "camera=(), microphone=(), geolocation=(), payment=()",
  );
  expect(headers["cross-origin-opener-policy"]).toBe("same-origin");
  expect(headers["cross-origin-resource-policy"]).toBe("same-origin");
  expect(headers["x-dns-prefetch-control"]).toBe("off");
  expect(headers["x-powered-by"]).toBeUndefined();
});

test("all network requests are same-origin", async ({ page }) => {
  const externalRequests: string[] = [];
  page.on("request", (request) => {
    if (!/^https?:/i.test(request.url())) {
      return;
    }
    if (new URL(request.url()).origin !== ORIGIN) {
      externalRequests.push(request.url());
    }
  });

  const health = waitForHealthResponse(page);
  await page.goto("/");
  await health;
  await expect(page.getByText(/service status: ok/i)).toBeVisible();

  expect(externalRequests).toEqual([]);
});
