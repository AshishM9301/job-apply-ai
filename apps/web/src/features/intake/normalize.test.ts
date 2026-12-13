import { describe, expect, it } from "vitest";
import { buildDocument, normalizeText } from "./normalize";

describe("normalizeText", () => {
  it("normalizes CRLF/CR and removes control characters", () => {
    expect(normalizeText("a\r\nb\rc\u0000\u0007 ")).toBe("a\nb\nc");
  });

  it("preserves tabs and newlines", () => {
    expect(normalizeText("\tindented\nnext")).toBe("\tindented\nnext");
  });

  it("trims trailing spaces per line but keeps indentation", () => {
    expect(normalizeText("  keep   \nnext\t\t")).toBe("  keep\nnext");
  });

  it("collapses runs above two blank lines", () => {
    expect(normalizeText("a\n\n\n\n\nb")).toBe("a\n\n\nb");
    expect(normalizeText("a\n\n\nb")).toBe("a\n\n\nb");
  });
});

describe("buildDocument", () => {
  it("keeps page order and satisfies the slice invariant", () => {
    const document = buildDocument(["first page", "second page"]);
    expect(document.pageSpans).toHaveLength(2);
    for (const span of document.pageSpans) {
      const expected = span.page === 1 ? "first page" : "second page";
      expect(document.text.slice(span.start, span.end)).toBe(expected);
    }
    expect(document.pageSpans[0]?.start).toBeLessThan(document.pageSpans[1]?.start ?? -1);
  });

  it("reconstructs each line and keeps offsets monotonic", () => {
    const document = buildDocument(["alpha\nbeta", "gamma"]);
    expect(document.lineSpans.map((span) => document.text.slice(span.start, span.end))).toEqual([
      "alpha",
      "beta",
      "gamma",
    ]);
    let previousEnd = -1;
    for (const span of document.lineSpans) {
      expect(span.start).toBeGreaterThanOrEqual(previousEnd);
      expect(span.end).toBeGreaterThanOrEqual(span.start);
      previousEnd = span.end;
    }
  });

  it("does not add a trailing empty line span", () => {
    const document = buildDocument(["line\n"]);
    expect(document.lineSpans).toHaveLength(1);
  });
});
