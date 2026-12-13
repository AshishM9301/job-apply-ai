/** Shared types for browser-side PDF intake. */

export interface PageSpan {
  page: number;
  start: number;
  end: number;
}

export interface LineSpan {
  page: number;
  line: number;
  start: number;
  end: number;
}

export interface NormalizedDocument {
  /** Normalized text. All offsets are UTF-16 code-unit offsets into it. */
  text: string;
  pageSpans: PageSpan[];
  lineSpans: LineSpan[];
}

export interface PdfLimits {
  maxFileBytes: number;
  maxPages: number;
  maxChars: number;
}

export type PdfErrorCode =
  | "E_FILE_TOO_LARGE"
  | "E_TOO_MANY_PAGES"
  | "E_TOO_MUCH_TEXT"
  | "E_ENCRYPTED_PDF"
  | "E_UNSUPPORTED_DOCUMENT"
  | "E_INVALID_PDF";
