import { describe, expect, it, vi } from "vitest";
import { extractPdfText, mapPdfError } from "./extract";
import { PdfExtractionError } from "./errors";
import { buildCorruptBytes, buildEmptyPdf, buildTextPdf } from "./pdf-test-fixtures";
import { installTypedArrayPolyfills } from "./pdf-test-polyfills";

installTypedArrayPolyfills();

const SENTENCE = "Hello world from a synthetic PDF document.";

async function expectCode(promise: Promise<unknown>, code: string): Promise<void> {
  await expect(promise).rejects.toSatisfy(
    (error: unknown) => error instanceof PdfExtractionError && error.code === code,
  );
}

describe("extractPdfText", () => {
  it("extracts a single-page PDF with one page span", async () => {
    const document = await extractPdfText(buildTextPdf([[SENTENCE]]));
    expect(document.text).toContain(SENTENCE);
    expect(document.pageSpans).toHaveLength(1);
    const span = document.pageSpans[0];
    expect(span?.page).toBe(1);
    expect(document.text.slice(span?.start ?? 0, span?.end ?? 0)).toBe(document.text);
  });

  it("preserves page order and spans for two pages", async () => {
    const document = await extractPdfText(
      buildTextPdf([["First page content here."], ["Second page content here."]]),
    );
    expect(document.pageSpans).toHaveLength(2);
    expect(document.text.slice(document.pageSpans[0]?.start ?? 0, document.pageSpans[0]?.end ?? 0)).toContain("First");
    expect(document.text.slice(document.pageSpans[1]?.start ?? 0, document.pageSpans[1]?.end ?? 0)).toContain("Second");
    expect(document.pageSpans[0]?.end ?? 0).toBeLessThan(document.pageSpans[1]?.start ?? -1);
  });

  it("reconstructs lines with monotonic offsets", async () => {
    const document = await extractPdfText(buildTextPdf([["Line one", "Line two", "Line three"]]));
    expect(document.lineSpans.length).toBeGreaterThanOrEqual(3);
    const lines = document.lineSpans.map((span) => document.text.slice(span.start, span.end));
    expect(lines).toContain("Line one");
    expect(lines).toContain("Line three");
    let previousEnd = -1;
    for (const span of document.lineSpans) {
      expect(span.start).toBeGreaterThanOrEqual(previousEnd);
      previousEnd = span.end;
    }
  });

  it("rejects an empty PDF as unsupported", async () => {
    await expectCode(extractPdfText(buildEmptyPdf()), "E_UNSUPPORTED_DOCUMENT");
  });

  it("rejects corrupt bytes as invalid", async () => {
    await expectCode(extractPdfText(buildCorruptBytes()), "E_INVALID_PDF");
  });

  it("rejects oversized files before parsing", async () => {
    await expectCode(
      extractPdfText(buildTextPdf([[SENTENCE]]), {
        maxFileBytes: 10,
        maxPages: 30,
        maxChars: 200_000,
      }),
      "E_FILE_TOO_LARGE",
    );
  });

  it("rejects documents over the page limit", async () => {
    await expectCode(
      extractPdfText(buildTextPdf([["Page one is long enough."], ["Page two is long enough."]]), {
        maxFileBytes: 10 * 1024 * 1024,
        maxPages: 1,
        maxChars: 200_000,
      }),
      "E_TOO_MANY_PAGES",
    );
  });

  it("rejects documents over the character limit", async () => {
    await expectCode(
      extractPdfText(buildTextPdf([[SENTENCE]]), {
        maxFileBytes: 10 * 1024 * 1024,
        maxPages: 30,
        maxChars: 5,
      }),
      "E_TOO_MUCH_TEXT",
    );
  });

  it("maps PDF.js error names without using messages", () => {
    expect(mapPdfError({ name: "PasswordException" }).code).toBe("E_ENCRYPTED_PDF");
    expect(mapPdfError({ name: "InvalidPDFException" }).code).toBe("E_INVALID_PDF");
    expect(mapPdfError(new Error("secret detail")).message).not.toContain("secret detail");
  });

  it("makes no network calls during extraction", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const openSpy = vi.spyOn(XMLHttpRequest.prototype, "open");
    const sendSpy = vi.spyOn(XMLHttpRequest.prototype, "send");
    const beaconSpy =
      typeof navigator.sendBeacon === "function"
        ? vi.spyOn(navigator, "sendBeacon")
        : undefined;
    const websocketSpy = vi.spyOn(globalThis, "WebSocket");

    await extractPdfText(buildTextPdf([[SENTENCE]]));

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(openSpy).not.toHaveBeenCalled();
    expect(sendSpy).not.toHaveBeenCalled();
    expect(beaconSpy?.mock.calls ?? []).toEqual([]);
    expect(websocketSpy).not.toHaveBeenCalled();

    fetchSpy.mockRestore();
    openSpy.mockRestore();
    sendSpy.mockRestore();
    beaconSpy?.mockRestore();
    websocketSpy.mockRestore();
  });
});
