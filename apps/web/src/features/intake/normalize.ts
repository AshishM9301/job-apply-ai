import type { LineSpan, NormalizedDocument, PageSpan } from "./types";

/**
 * Normalize one page of extracted text deterministically:
 * - CRLF and lone CR become LF;
 * - NUL and C0 control characters are removed except `\n` and `\t`;
 * - trailing spaces/tabs are trimmed per line;
 * - runs of more than two blank lines collapse to two.
 */
export function normalizeText(input: string): string {
  let text = input.replace(/\r\n?/g, "\n");
  text = text.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "");
  text = text
    .split("\n")
    .map((line) => line.replace(/[ \t]+$/, ""))
    .join("\n");
  return text.replace(/\n{4,}/g, "\n\n\n");
}

/**
 * Join normalized pages into one document and compute locators.
 *
 * Offsets are UTF-16 code-unit offsets (JavaScript string indexing). A single
 * `\n` separator between pages occupies the gap between consecutive page
 * spans, so `text.slice(span.start, span.end)` is exactly that page's text.
 */
export function buildDocument(pages: string[]): NormalizedDocument {
  let text = "";
  const pageSpans: PageSpan[] = [];
  const lineSpans: LineSpan[] = [];

  pages.forEach((pageText, index) => {
    if (index > 0) text += "\n";
    const pageNumber = index + 1;
    const pageStart = text.length;
    text += pageText;
    pageSpans.push({ page: pageNumber, start: pageStart, end: text.length });

    const segments = pageText.split("\n");
    let lineStart = pageStart;
    segments.forEach((segment, segmentIndex) => {
      const isTrailingEmpty = segmentIndex === segments.length - 1 && segment === "";
      if (!isTrailingEmpty) {
        lineSpans.push({
          page: pageNumber,
          line: segmentIndex + 1,
          start: lineStart,
          end: lineStart + segment.length,
        });
      }
      lineStart += segment.length + 1;
    });
  });

  return { text, pageSpans, lineSpans };
}
