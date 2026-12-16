import { test, expect, type Page } from "@playwright/test";
import {
  buildEmptyPdf,
  buildTextPdf,
} from "@/features/intake/pdf-test-fixtures";

const ORIGIN = "http://127.0.0.1:3100";
const SENTINEL_TEXT = "UNIQUE_CANARY_SENTINEL_TEXT";
const XSS_TEXT = '<img src=x onerror="window.__xss=1">';

function pdfBuffer(pages: string[][]): Buffer {
  return Buffer.from(buildTextPdf(pages));
}

async function upload(page: Page, name: string, buffer: Buffer): Promise<void> {
  await page.getByLabel("Resume PDF").setInputFiles({
    name,
    mimeType: "application/pdf",
    buffer,
  });
}

test("/intake loads with a labelled file input", async ({ page }) => {
  await page.goto("/intake");
  await expect(
    page.getByRole("heading", { level: 1, name: "Document intake" }),
  ).toBeVisible();
  await expect(page.getByLabel("Resume PDF")).toBeVisible();
});

test("extracts a single-page PDF and shows page/character counts", async ({ page }) => {
  await page.goto("/intake");
  await upload(page, "resume.pdf", pdfBuffer([[`Hello ${SENTINEL_TEXT}`]]));

  await expect(page.getByText(/Extracted 1 page\(s\), \d+ characters\./)).toBeVisible();
  await expect(page.getByLabel("Extracted text")).toContainText(SENTINEL_TEXT);
});

test("extracts a multi-page PDF in page order", async ({ page }) => {
  await page.goto("/intake");
  await upload(
    page,
    "resume.pdf",
    pdfBuffer([["First page content."], ["Second page content."]]),
  );

  await expect(page.getByText(/Extracted 2 page\(s\)/)).toBeVisible();
  const text = (await page.getByLabel("Extracted text").textContent()) ?? "";
  expect(text).toContain("First page content.");
  expect(text).toContain("Second page content.");
  expect(text.indexOf("First page content.")).toBeLessThan(
    text.indexOf("Second page content."),
  );
});

test("shows an actionable message for a scanned-like PDF", async ({ page }) => {
  await page.goto("/intake");
  await upload(page, "scan.pdf", Buffer.from(buildEmptyPdf()));

  await expect(page.getByRole("main").getByRole("alert")).toContainText("scanned PDF");
});

test("shows an actionable message for an oversized file", async ({ page }) => {
  await page.goto("/intake");
  await page.getByLabel("Resume PDF").setInputFiles({
    name: "big.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.alloc(10 * 1024 * 1024 + 1, 1),
  });

  await expect(page.getByRole("main").getByRole("alert")).toContainText("too large");
});

test("renders injected markup as inert text", async ({ page }) => {
  const dialogs: string[] = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    await dialog.dismiss();
  });

  await page.goto("/intake");
  await upload(page, "xss.pdf", pdfBuffer([[`Before ${XSS_TEXT} after`]]));

  const output = page.getByLabel("Extracted text");
  await expect(output).toContainText("Before");
  await expect(output).toContainText(XSS_TEXT);
  expect(
    await page.evaluate(() => (window as unknown as { __xss?: number }).__xss),
  ).toBeUndefined();
  expect(dialogs).toEqual([]);
});

test("sends no PDF bytes or extracted text over the network", async ({ page }) => {
  const requests: Array<{ url: string; body: string | null }> = [];
  page.on("request", (request) => {
    requests.push({ url: request.url(), body: request.postData() ?? null });
  });

  await page.goto("/intake");
  await upload(page, "resume.pdf", pdfBuffer([[`Network canary ${SENTINEL_TEXT}`]]));
  await expect(page.getByLabel("Extracted text")).toContainText(SENTINEL_TEXT);

  expect(requests.length).toBeGreaterThan(0);
  expect(requests.map((request) => request.url)).toContainEqual(
    expect.stringContaining("pdf.worker"),
  );
  for (const request of requests) {
    if (!/^https?:/i.test(request.url)) continue;
    expect(new URL(request.url).origin, request.url).toBe(ORIGIN);
    expect(request.body ?? "").not.toContain("%PDF");
    expect(request.body ?? "").not.toContain(SENTINEL_TEXT);
  }
});

test("keyboard: file input is reachable and status is announced", async ({ page }) => {
  await page.goto("/intake");

  const input = page.getByLabel("Resume PDF");
  await input.focus();
  await expect(input).toBeFocused();

  const live = page.locator('[aria-live="polite"]');
  await expect(live).toBeAttached();

  // The input and live region exist in SSR HTML before React attaches handlers.
  // Setting the file before hydration misses onChange entirely, leaving the
  // region empty (RV64-SF-001 artifact). Wait for React's own props/fiber
  // marker on this element - a specific observable ready state, not a sleep.
  await page.waitForFunction(() => {
    const element = document.getElementById("pdf-file");
    if (element === null) return false;
    return Object.keys(element).some(
      (key) => key.startsWith("__reactProps$") || key.startsWith("__reactFiber$"),
    );
  });

  // On a cold dev compile the on-demand PDF.js worker import can exceed the
  // default 5 s expectation. Tie the wait to that concrete asset response.
  const workerReady = page.waitForResponse(
    (response) => response.url().includes("pdf.worker") && response.ok(),
    { timeout: 60_000 },
  );
  await upload(page, "resume.pdf", pdfBuffer([[`Keyboard ${SENTINEL_TEXT}`]]));
  await workerReady;
  await expect(live).toContainText("Extracted");
  await expect(page.getByLabel("Extracted text")).toContainText(SENTINEL_TEXT);
});
