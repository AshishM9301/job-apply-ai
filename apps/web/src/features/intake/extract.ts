import { getDocument } from "pdfjs-dist";
import { PdfExtractionError } from "./errors";
import { DEFAULT_PDF_LIMITS } from "./limits";
import { buildDocument, normalizeText } from "./normalize";
import type { NormalizedDocument, PdfLimits } from "./types";

/** Fewer non-whitespace characters than this means the PDF has no usable text. */
export const MIN_TEXT_CHARACTERS = 20;

interface TextItemLike {
  str?: unknown;
  hasEOL?: unknown;
}

function reconstructPageText(items: readonly unknown[]): string {
  let text = "";
  for (const item of items) {
    const candidate = item as TextItemLike;
    if (typeof candidate.str === "string") text += candidate.str;
    if (candidate.hasEOL === true) text += "\n";
  }
  return text;
}

/** Map PDF.js failures to the public taxonomy by error name (never by message). */
export function mapPdfError(error: unknown): PdfExtractionError {
  const name =
    typeof error === "object" && error !== null
      ? (error as { name?: unknown }).name
      : undefined;
  if (name === "PasswordException") {
    return new PdfExtractionError("E_ENCRYPTED_PDF");
  }
  return new PdfExtractionError("E_INVALID_PDF");
}

function isBytes(value: File | Uint8Array): value is Uint8Array {
  // Realm-safe: `instanceof` can fail for typed arrays created in another
  // realm (for example under jsdom in tests).
  return ArrayBuffer.isView(value);
}

/**
 * Extract normalized text and locators from a PDF entirely in memory.
 *
 * The binary is never transmitted or stored. The PDF document is always
 * destroyed in `finally`.
 */
export async function extractPdfText(
  file: File | Uint8Array,
  limits: PdfLimits = DEFAULT_PDF_LIMITS,
): Promise<NormalizedDocument> {
  if (!isBytes(file) && file.size > limits.maxFileBytes) {
    throw new PdfExtractionError("E_FILE_TOO_LARGE");
  }
  const bytes = isBytes(file) ? file : new Uint8Array(await file.arrayBuffer());
  if (bytes.byteLength > limits.maxFileBytes) {
    throw new PdfExtractionError("E_FILE_TOO_LARGE");
  }

  const loadingTask = getDocument({
    data: bytes,
    // pdfjs-dist 6 no longer exposes `isEvalSupported` and contains no direct
    // eval() calls, so the extraction path is eval-free by construction.
    useWorkerFetch: false,
    disableAutoFetch: true,
    disableStream: true,
    verbosity: 0,
  });

  try {
    const document = await loadingTask.promise.catch((error: unknown) => {
      throw mapPdfError(error);
    });

    if (document.numPages > limits.maxPages) {
      throw new PdfExtractionError("E_TOO_MANY_PAGES");
    }

    const pages: string[] = [];
    let characterCount = 0;
    for (let pageNumber = 1; pageNumber <= document.numPages; pageNumber++) {
      const page = await document.getPage(pageNumber);
      try {
        const content = await page.getTextContent();
        const pageText = normalizeText(reconstructPageText(content.items));
        characterCount += pageText.length;
        if (characterCount > limits.maxChars) {
          throw new PdfExtractionError("E_TOO_MUCH_TEXT");
        }
        pages.push(pageText);
      } finally {
        page.cleanup();
      }
    }

    const normalized = buildDocument(pages);
    if (normalized.text.replace(/\s/g, "").length < MIN_TEXT_CHARACTERS) {
      throw new PdfExtractionError("E_UNSUPPORTED_DOCUMENT");
    }
    return normalized;
  } finally {
    // Destroys the document and its worker. Cleanup failures are not surfaced.
    await loadingTask.destroy().catch(() => undefined);
  }
}
