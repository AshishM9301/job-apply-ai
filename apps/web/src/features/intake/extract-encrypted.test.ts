import { describe, expect, it, vi } from "vitest";
import { extractPdfText } from "./extract";
import { PdfExtractionError } from "./errors";

const destroy = vi.fn(() => Promise.resolve());

// No real encrypted fixture is available, so PDF.js is mocked to reject with a
// PasswordException-shaped error.
vi.mock("pdfjs-dist", () => ({
  getDocument: vi.fn(() => ({
    promise: Promise.reject(
      Object.assign(new Error("Password required"), { name: "PasswordException" }),
    ),
    destroy,
  })),
}));

describe("extractPdfText with an encrypted PDF", () => {
  it("rejects with E_ENCRYPTED_PDF and destroys the loading task", async () => {
    await expect(extractPdfText(new Uint8Array([1, 2, 3]))).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof PdfExtractionError && error.code === "E_ENCRYPTED_PDF",
    );
    expect(destroy).toHaveBeenCalled();
  });
});
