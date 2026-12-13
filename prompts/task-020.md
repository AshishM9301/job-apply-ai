# T-020 — Client-side PDF text extraction and normalization

**Status:** `READY`
**Type:** Non-AI (browser intake)
**Dependencies:** T-002 (`VERIFIED`)
**Decisions required:** None. D-007 is accepted (client-side PDF extraction/generation; English text PDFs first; OCR deferred).
**Evaluation gate:** N/A — no AI behavior. Browser E2E is required for the UI/no-upload checks.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.3 (FR-INGEST-001–004), §5.6 (NFR-COMP-002), §5.2 (NFR-SEC-008/009)
3. `ARCHITECTURE.md` §13 (PDF pipeline), §4 (boundaries), §12 (evaluation isolation)
4. `PRIVACY.md` §4 (data flows), §6 (retention), §12 (guarantees)
5. `THREAT_MODEL.md` §5.3 (application input and model behavior)
6. `DECISIONS.md` D-007, D-019, D-024
7. `NOTES.md` T-020
8. `REVIEW.md` §5
9. `reports/reviews/RV-002.md` and `RV-007.md` (web baseline)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Extract text from English text-based PDFs **in the browser**, normalize it while preserving page/line/
character locators needed for evidence, enforce size/page/character limits, reject encrypted, scanned,
empty, or corrupt documents with actionable messages, and provide a minimal accessible `/intake` page
plus browser tests proving no PDF binary is uploaded and extracted text cannot execute as HTML.

No OCR, no server-side parsing, no PDF generation (T-038), no tool workflow (T-029).

---

## 3. Hard constraints

1. The PDF binary never leaves the browser. No upload, fetch, XHR, beacon, WebSocket, or server action with the file or its bytes.
2. Do not add a server route that accepts documents.
3. Do not store extracted text in `localStorage`, `sessionStorage`, IndexedDB, cookies, or the URL.
4. Do not log extracted text, file names, or file bytes. Errors are user-safe and content-free.
5. Do not use a third-party PDF service, CDN worker, or external font/script. The PDF.js worker must be served same-origin.
6. Do not add OCR, scanned-PDF recovery, or image extraction.
7. Do not weaken existing tests or security headers.
8. Do not edit planning documents or `prompts/`.
9. Do not run Git write commands.
10. Do not claim performance targets; measure only.

---

## 4. Allowed paths

```text
apps/web/src/features/intake/**
apps/web/src/app/(tools)/intake/**
apps/web/e2e/**
apps/web/**              (test files only)
packages/ui/**           (only if a shared primitive is genuinely needed)
apps/web/package.json
pnpm-lock.yaml
```

Manager authorization (2026-12-13): `pdfjs-dist` may be added as an exact-pinned direct dependency with the lockfile update. The minimal `/intake` page is authorized so browser-level extraction and no-upload checks can run; T-029 extends it into the shared tool input.

Do not modify `apps/web/next.config.ts`, `apps/web/playwright.config.ts`, root manifests, `apps/web/src/server/**`, or the AI service.

---

## 5. Authorized network access

- npm registry for installing `pdfjs-dist` and updating the lockfile.
- Nothing else. Do not download a worker or fonts from a CDN.

---

## 6. Required implementation

### 6.1 Dependency and worker

- Add `pdfjs-dist` with an exact version to `apps/web/package.json`; update and commit-to-working-tree `pnpm-lock.yaml`; verify `pnpm install --frozen-lockfile`.
- Configure the PDF.js worker so it is served from the same origin and loads in the browser. Use a supported Next.js/Turbopack pattern (for example `new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url)`). If bundling the worker fails, a documented same-origin copy into a static asset path is acceptable. Never use a CDN.
- Set `isEvalSupported: false` (no `eval` in the extraction path) and disable any feature that requires network access.
- If the worker cannot be made to work, stop and report; do not silently run extraction on the main thread without recording it.

### 6.2 Extraction pipeline

Create a pure, testable module under `apps/web/src/features/intake/`:

```ts
extractPdfText(file: File | Uint8Array, limits?: PdfLimits): Promise<NormalizedDocument>
```

Behavior:

1. Reject by file size before parsing (`E_FILE_TOO_LARGE`).
2. Parse with PDF.js from the in-memory bytes.
3. Map `PasswordException` → `E_ENCRYPTED_PDF`.
4. Map other parse failures → `E_INVALID_PDF`.
5. Reject when `numPages > MAX_PAGES` (`E_TOO_MANY_PAGES`).
6. Per page, get the text content and reconstruct lines using item `hasEOL`/`str` rather than joining everything with spaces.
7. Abort with `E_TOO_MUCH_TEXT` when the normalized character count exceeds `MAX_CHARS`.
8. If the whole document has almost no selectable text (for example fewer than 20 non-whitespace characters total), return `E_UNSUPPORTED_DOCUMENT` with a scanned-PDF explanation.
9. Always `destroy()` the PDF document/worker in `finally`.

Initial limits (constants in the module, documented; not in `.env.example` yet):

```text
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES      = 30
MAX_CHARS      = 200_000
```

### 6.3 Normalization and locators

```ts
interface PageSpan { page: number; start: number; end: number }
interface LineSpan { page: number; line: number; start: number; end: number }
interface NormalizedDocument {
  text: string;
  pageSpans: PageSpan[];
  lineSpans: LineSpan[];
}
```

Normalization rules (deterministic and documented):

- `\r\n` and `\r` → `\n`.
- Remove NUL and C0 control characters except `\n` and `\t`.
- Collapse runs of more than two blank lines to two.
- Trim trailing spaces per line; do not join words across line boundaries in a way that changes the source text.
- Page boundaries are represented in `pageSpans`; text order is page order.
- Offsets are UTF-16 code-unit offsets into `text` (document this; it matches JavaScript string indexing).
- Invariant: for each span, `text.slice(start, end)` returns the corresponding page/line text.

### 6.4 Error taxonomy and messages

```ts
type PdfErrorCode =
  | 'E_FILE_TOO_LARGE'
  | 'E_TOO_MANY_PAGES'
  | 'E_TOO_MUCH_TEXT'
  | 'E_ENCRYPTED_PDF'
  | 'E_UNSUPPORTED_DOCUMENT'
  | 'E_INVALID_PDF';
```

Each error has a short, actionable, user-safe message, for example:

- `E_FILE_TOO_LARGE`: "This file is too large (maximum 10 MB)."
- `E_ENCRYPTED_PDF`: "This PDF is password-protected. Remove the password or paste the text instead."
- `E_UNSUPPORTED_DOCUMENT`: "No selectable text was found. This may be a scanned PDF; OCR is not supported. Paste the text instead."
- `E_INVALID_PDF`: "This file could not be read as a PDF."

Messages never include the file name, bytes, parser stack, or internal path.

### 6.5 Minimal `/intake` page

- Server page with an `h1` and a short description; renders a client `PdfIntake` component.
- File input with a visible label (`accept="application/pdf"`), disabled state while extracting, and a clear button.
- On success: show page count, character count, and the normalized text in a read-only `<pre>` or textarea (rendered as text).
- On error: `role="alert"` message from the taxonomy.
- Announce status with `aria-live="polite"`; fully keyboard operable; no color-only status.
- No network calls, no storage, no analytics.
- Keep the page minimal; T-029 owns the full shared input experience and the paste path.

### 6.6 No-upload enforcement

- The extraction path must not call `fetch`, `XMLHttpRequest`, `navigator.sendBeacon`, `WebSocket`, or a server action with document content.
- Add a unit test that spies on those APIs and asserts zero calls during extraction.
- Add a Playwright test that records every request during extraction and asserts:
  - no request body contains the PDF bytes or extracted text;
  - no request targets a non-local origin;
  - the only requests are the page's own assets and the same-origin worker/module.

---

## 7. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Add `pdfjs-dist` and update the lockfile; verify frozen install.
4. Implement types, limits, normalization, locators, and the extraction module.
5. Implement the error taxonomy.
6. Implement the `PdfIntake` component and `/intake` page.
7. Write the synthetic PDF test helper (text single-page, multi-page, empty) and unit tests.
8. Write Playwright tests (§8).
9. Run the full command set and fix failures.
10. Re-run `pnpm run verify:structure` and `git status --short`.
11. Write `reports/implementation/T-020.md`.
12. Stop. Do not start T-021 or T-029.

---

## 8. Tests and commands

```powershell
pnpm install --frozen-lockfile
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
pnpm --filter @applysmart/web test:e2e
pnpm run verify:structure
```

### Unit tests (Vitest)

- Single-page text PDF → expected text and one page span.
- Two-page PDF → page spans in order; `text.slice(span)` matches each page.
- Line spans reconstruct each line; offsets are monotonic.
- Blank/empty PDF → `E_UNSUPPORTED_DOCUMENT`.
- Corrupt bytes → `E_INVALID_PDF`.
- Encrypted → `E_ENCRYPTED_PDF` (mock PDF.js rejection with a `PasswordException` if a real encrypted fixture is unavailable; state which).
- File larger than the limit → `E_FILE_TOO_LARGE` without parsing.
- Page count over the limit → `E_TOO_MANY_PAGES`.
- Character count over the limit → `E_TOO_MUCH_TEXT`.
- Control characters removed; CRLF normalized.
- Network spies (fetch/XHR/beacon) → zero calls.

### Browser E2E (Playwright)

- `/intake` loads; upload a text PDF; extracted text appears; page/char counts shown.
- Multi-page PDF.
- Empty/scanned-like PDF → actionable message.
- Oversized file → actionable message.
- PDF whose text contains `<img src=x onerror="window.__xss=1">` → rendered as text, `window.__xss` undefined, no dialog.
- Request inspection: no PDF bytes or extracted text in any request; no cross-origin request during extraction.
- Keyboard: file input reachable and labelled; status announced.

Generate PDFs programmatically in a test helper (a minimal PDF writer is enough); do not add a PDF-generation dependency. Do not commit binaries.

---

## 9. Acceptance criteria

1. Text PDFs extract correctly with page/line/char locators that satisfy the slice invariant.
2. Multi-page documents preserve page order and spans.
3. Scanned/empty, encrypted, oversized, over-page, over-character, and corrupt files produce distinct, actionable, content-free errors.
4. No PDF binary or extracted text is sent over the network; browser request inspection proves it.
5. Extracted text is rendered as text; the XSS fixture is inert.
6. Limits are enforced and documented.
7. No storage of extracted text in browser persistence.
8. The same-origin PDF.js worker loads; no CDN or third-party service.
9. Existing web tests, lint, typecheck, and build still pass.
10. Playwright tests pass with the committed configuration.
11. `pnpm run verify:structure` passes.
12. Only allowed paths changed; no Git write command ran.
13. `reports/implementation/T-020.md` is complete and honest with measured extraction times.

---

## 10. Privacy and security requirements

- Local extraction only; the host never receives the PDF or its text.
- Treat PDF text as untrusted data: render as text, never `dangerouslySetInnerHTML`.
- No payload logging; no file names in logs or errors.
- No persistence in browser storage; clear in-memory state on unmount.
- No third-party scripts, fonts, CDNs, analytics, or telemetry.
- Disable `eval` in PDF.js.
- Worker and all assets are same-origin.
- Do not weaken CSP or security headers (T-045 hardens CSP later).

Threats touched: TM-015–TM-019 (untrusted documents, injection, malformed PDFs), TM-016 (XSS), TM-020/TM-034 (log leakage), TM-018 (PDF limits).

---

## 11. Performance and evaluation

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset.
- Measure and record: extraction time for 1, 5, and 10 pages (and file sizes), page count, character count, and peak memory if available. Label them single local observations; no target is claimed.
- Do not benchmark against a target; T-048 owns performance claims.

---

## 12. STOP conditions

Stop and report if:

- A same-origin PDF.js worker cannot be made to work without a CDN or a new third-party service.
- A dependency beyond `pdfjs-dist` is required (including a PDF-generation library for fixtures).
- Browser tests cannot run in the environment (report them `NOT RUN`; do not claim pass).
- Extraction would require uploading the file.
- An existing test or security header would need weakening.
- A planning document or out-of-scope file would need to change.
- A secret or `.env` file is encountered. Do not open it.

Report the blocker, evidence, options, and the decision needed.

---

## 13. Report format

Write `reports/implementation/T-020.md`:

```markdown
# Implementation Report - T-020

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Dependency change
pdfjs-dist version, worker strategy, lockfile evidence.

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Vitest - pass/fail, counts
- Playwright - pass/fail, counts
- Network inspection - pass/fail
- XSS fixture - pass/fail
- Structure verifier - pass/fail

## Evaluation gate
N/A - non-AI task. No evaluation result is claimed.

## Measurements
- Extraction times and file/page/char sizes
- Worker load observation

## Privacy and security review
No upload, no storage, no logging, XSS handling, same-origin assets.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-029 and T-021 are separate tasks and are not authorized by this prompt.
