/**
 * Test-only minimal PDF writer.
 *
 * Not imported by the application. Produces simple text PDFs so intake tests
 * and browser tests do not need a PDF-generation dependency. No binary is
 * committed: fixtures are built in memory.
 */

function escapePdfText(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}

function buildContentStream(lines: string[]): string {
  if (lines.length === 0) return "";
  const drawn = lines.map((line) => `(${escapePdfText(line)}) Tj T*`).join("\n");
  return `BT /F1 12 Tf 72 720 Td 16 TL\n${drawn}\nET`;
}

/** Build a text PDF; each page is a list of lines. */
export function buildTextPdf(pages: string[][]): Uint8Array {
  const pageCount = Math.max(pages.length, 1);
  const fontId = 3 + pageCount * 2;
  const objects: string[] = [];

  objects.push("<< /Type /Catalog /Pages 2 0 R >>");
  const kids = Array.from({ length: pageCount }, (_, index) => `${3 + index * 2} 0 R`).join(" ");
  objects.push(`<< /Type /Pages /Kids [${kids}] /Count ${pageCount} >>`);

  for (let index = 0; index < pageCount; index++) {
    const pageId = 3 + index * 2;
    const stream = buildContentStream(pages[index] ?? []);
    objects.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 ${fontId} 0 R >> >> /Contents ${pageId + 1} 0 R >>`,
    );
    objects.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  }

  objects.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");

  let body = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((object, index) => {
    offsets.push(body.length);
    body += `${index + 1} 0 obj\n${object}\nendobj\n`;
  });

  const xrefOffset = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) {
    body += `${String(offset).padStart(10, "0")} 00000 n \n`;
  }
  body += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`;

  return new TextEncoder().encode(body);
}

/** A PDF with one page and no text (scanned-like). */
export function buildEmptyPdf(): Uint8Array {
  return buildTextPdf([[]]);
}

/** Bytes that are not a PDF. */
export function buildCorruptBytes(): Uint8Array {
  return new TextEncoder().encode("this is not a pdf file");
}
