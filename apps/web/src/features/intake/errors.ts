import type { PdfErrorCode } from "./types";

/** User-safe messages. They never include file names, bytes, or parser details. */
export const PDF_ERROR_MESSAGES: Record<PdfErrorCode, string> = {
  E_FILE_TOO_LARGE: "This file is too large (maximum 10 MB).",
  E_TOO_MANY_PAGES: "This PDF has too many pages (maximum 30).",
  E_TOO_MUCH_TEXT: "This PDF contains too much text (maximum 200,000 characters).",
  E_ENCRYPTED_PDF:
    "This PDF is password-protected. Remove the password or paste the text instead.",
  E_UNSUPPORTED_DOCUMENT:
    "No selectable text was found. This may be a scanned PDF; OCR is not supported. Paste the text instead.",
  E_INVALID_PDF: "This file could not be read as a PDF.",
};

export class PdfExtractionError extends Error {
  readonly code: PdfErrorCode;

  constructor(code: PdfErrorCode) {
    super(PDF_ERROR_MESSAGES[code]);
    this.name = "PdfExtractionError";
    this.code = code;
  }
}
