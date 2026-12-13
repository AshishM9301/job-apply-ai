import type { PdfLimits } from "./types";

/** Intake limits. Documented here; not part of the environment contract yet. */
export const MAX_FILE_BYTES = 10 * 1024 * 1024;
export const MAX_PAGES = 30;
export const MAX_CHARS = 200_000;

export const DEFAULT_PDF_LIMITS: PdfLimits = {
  maxFileBytes: MAX_FILE_BYTES,
  maxPages: MAX_PAGES,
  maxChars: MAX_CHARS,
};
