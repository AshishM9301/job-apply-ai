# T-019 — Evidence model and claim ledger contract

**Status:** `READY`
**Type:** Non-AI contract/schema foundation
**Dependencies:** T-007 (`VERIFIED`), T-013 (`VERIFIED`), T-013A (`VERIFIED`)
**Decisions required:** None. D-006 is accepted.
**Evaluation gate:** N/A for model quality; the evidence/claim validator is deterministic.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.4 (FR-EVID-001–005), §4.9 (FR-GEN-003/004), §5.2 (NFR-SEC-008)
3. `EVALS.md` §4, §5, §7 (claim-verification thresholds as proposals)
4. `ARCHITECTURE.md` §9.3 (evidence and claim ledger), §6 (contracts), §10 (retrieval boundary)
5. `PRIVACY.md` §2, §4, §6.4
6. `THREAT_MODEL.md` §5.3
7. `DECISIONS.md` D-006, D-024, D-033
8. `NOTES.md` T-019
9. `REVIEW.md` §5
10. `reports/reviews/RV-015.md` (contracts), `RV-020.md` (metrics), `RV-024.md` (structured output)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Implement the structured evidence and claim-ledger contract used by every tool:

- Pydantic models as the source of truth, exported to JSON Schema and generated Zod/TypeScript;
- stable evidence IDs derived from source, locator, and normalized text;
- validated source locators;
- distinct claim states (`supported`, `unsupported`, `user_confirmed`, `unknown`);
- a deterministic quote-support validator that rejects fabricated evidence;
- deduplication with conflict detection;
- shared synthetic fixtures validated on both sides;
- a versioned ledger envelope with a documented compatibility policy.

No tool workflows, retrieval, UI rendering, or model calls.

---

## 3. Hard constraints

1. No dependency beyond what is installed.
2. Do not call a model or the AI provider.
3. Do not log evidence or claim text. Only IDs, counts, and rule names.
4. Do not store evidence text in telemetry, metrics, or error messages.
5. Do not edit planning documents or `prompts/`.
6. Do not run Git write commands.
7. Do not read or modify `.env`.
8. Do not implement retrieval, matching, generation, or the UI.
9. Do not weaken the contract pipeline or hand-edit generated files.

---

## 4. Allowed paths

```text
services/ai/src/schemas/**
services/ai/src/validators/**
packages/contracts/**
services/ai/tests/**
```

Nothing else. `scripts/generate-contracts.ps1` may be **executed** but not modified.

---

## 5. Required implementation

### 5.1 Models

`services/ai/src/schemas/evidence.py`:

```python
class EvidenceSourceType(StrEnum):
    RESUME = "resume"
    JD = "jd"
    ANSWER = "answer"
    USER_CONFIRMED = "user_confirmed"

class ClaimKind(StrEnum):
    EXPERIENCE = "experience"
    SKILL = "skill"
    EDUCATION = "education"
    ACHIEVEMENT = "achievement"
    SUMMARY = "summary"
    OTHER = "other"

class ClaimStatus(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    USER_CONFIRMED = "user_confirmed"
    UNKNOWN = "unknown"

class SourceLocator(ContractModel):
    page: int | None = Field(default=None, ge=1)
    line_start: int | None = Field(default=None, ge=0)
    line_end: int | None = Field(default=None, ge=0)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)

class EvidenceItem(ContractModel):
    id: str            # ev_<16 hex>
    source_type: EvidenceSourceType
    source_id: str
    locator: SourceLocator | None
    text: str          # non-empty, bounded

class Claim(ContractModel):
    id: str            # clm_<16 hex> or caller-supplied, unique
    text: str
    kind: ClaimKind
    status: ClaimStatus
    evidence_ids: list[str] = []

class ClaimLedger(ContractModel):
    schemaVersion: Literal["1.0.0"] = "1.0.0"
    claims: list[Claim]
    evidence: list[EvidenceItem]
    warnings: list[str] = []
```

Rules:

- `ContractModel` gives `extra="forbid"`, camelCase aliases, and `serialize_by_alias=True`.
- `text` is non-empty, stripped, and bounded (document the maximum, for example 4,000 characters per item).
- `source_id` is non-empty and opaque; it never embeds a file path or user name.
- Locator validation: when both `line_*` are present, `line_end >= line_start`; same for `char_*`; a document evidence item must have at least one locator pair; `user_confirmed` may have `locator=None`.
- `evidence_ids` are unique within a claim.
- `Claim.id` values are unique within a ledger.

### 5.2 Stable evidence IDs

`services/ai/src/validators/evidence_ids.py`:

- `normalize_evidence_text(text)` documented (line endings, whitespace collapse, Unicode NFKC,
  casefold for matching only if documented).
- `evidence_id(source_type, source_id, locator, text) -> str` = `ev_` + first 16 hex characters of
  SHA-256 over a canonical JSON object (sorted keys, compact separators, UTF-8, `ensure_ascii=False`).
- Identical inputs → identical ID. Any change in source, locator, or normalized text → different ID.
- Collision handling: if the same ID maps to different canonical payloads, raise a typed error; never
  silently merge.

### 5.3 Deduplication

`services/ai/src/validators/evidence.py`:

- `dedupe_evidence(items) -> list[EvidenceItem]`: keep the first occurrence of each ID, preserve order.
- Same ID with a different payload → `EvidenceConflictError` naming the ID only.
- Claims may reference a deduped list.

### 5.4 Quote-support validator

`services/ai/src/validators/claims.py`:

```python
def validate_ledger(
    ledger: ClaimLedger,
    sources: Mapping[str, str],       # source_id -> original source text
) -> LedgerValidation:
    ...
```

`LedgerValidation` contains `valid`, `unsupported_claim_ids`, `unknown_claim_ids`,
`fabricated_evidence_ids`, `warnings`, and counts. It contains no claim or evidence text.

Rules:

- Every `evidence_id` referenced by a claim exists in the ledger.
- For `supported`: at least one evidence item, and **every** cited evidence quote must be present in
  `sources[source_id]` after the documented normalization. Otherwise the claim is invalid and the
  evidence ID is recorded as fabricated.
- For `user_confirmed`: at least one cited evidence item with `source_type == user_confirmed`; no
  document quote check. It is never reported as document-extracted.
- For `unknown`: no prose claim is emitted; the ID is recorded as unknown. `evidence_ids` must be
  empty (or documented).
- For `unsupported`: recorded in `unsupported_claim_ids`; the caller must remove or flag it.
- A missing source for a referenced evidence item is a validation failure (not a pass).
- Normalization must not be so permissive that a fabricated paraphrase passes. Document exactly what
  it does (for example: NFKC, collapse whitespace, casefold) and do not remove punctuation or reorder
  words.

### 5.5 Contract export

- Add the models to the export bundle (`services/ai/src/schemas/export.py` or its auto-collection).
- Run `scripts/generate-contracts.ps1` and include the regenerated JSON Schema and Zod/TS artifacts.
- `scripts/generate-contracts.ps1 -Check` must pass.
- Add a short section to `packages/contracts/README.md` describing the evidence/claim contract and its
  versioning (breaking → major).

### 5.6 Fixtures

`services/ai/tests/fixtures/contracts/` (the shared location used by both suites):

- `EvidenceItem.valid.json`, `Claim.valid.json`, `ClaimLedger.valid.json`
- `ClaimLedger.unknown_field.json`
- `ClaimLedger.bad_status.json`

All synthetic, with fictional source IDs and short synthetic text.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Implement the evidence/claim models and locator validation.
4. Implement stable IDs, dedupe, and conflicts.
5. Implement the ledger validator.
6. Add the fixtures and Python tests.
7. Export the contracts and regenerate.
8. Add the TS tests and run contracts test/typecheck/build.
9. Run the AI container suite, Ruff, mypy.
10. Run the drift check.
11. `pnpm run verify:structure` and `git status --short` again.
12. Write `reports/implementation/T-019.md`.
13. Stop. Do not start T-021 or T-032.

---

## 7. Tests and commands

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
pnpm --filter @applysmart/contracts test
pnpm --filter @applysmart/contracts typecheck
pnpm --filter @applysmart/contracts build

pnpm run verify:structure
```

Required Python tests:

- stable ID: same input twice → same; locator/text/source change → different.
- collision with a different payload → typed error.
- dedupe preserves order; conflicting duplicate → error.
- quote support: exact, whitespace-normalized, case-normalized → pass.
- fabricated quote (paraphrase or missing) → fail, evidence ID recorded.
- supported claim without evidence → fail.
- `unknown` and `user_confirmed` are distinct and validated.
- unsupported claim is recorded.
- unknown field rejected; bad enum rejected; locator bounds rejected.
- missing source → fail.
- sentinel evidence text never appears in logs or exception messages.
- round-trip: `model_dump_json()` → `model_validate_json()`.

Required TS tests:

- generated Zod parses the valid ledger fixture;
- rejects the unknown-field and bad-status fixtures;
- inferred TypeScript types compile.

---

## 8. Acceptance criteria

1. Evidence and claim models are canonical and exported; generated artifacts are committed to the working tree and drift-checked.
2. Evidence IDs are stable for identical inputs and differ when source, locator, or text changes.
3. Duplicate evidence is deduped; conflicting duplicates fail.
4. Fabricated quotes are rejected; supported claims require valid evidence; missing sources fail.
5. `unknown` and `user_confirmed` are distinct and never presented as document-extracted.
6. Unsupported claims are detectable and reported.
7. Unknown fields and invalid enums are rejected on both Pydantic and Zod sides.
8. Evidence/claim text never appears in logs or errors (sentinel test).
9. AI container suite, Ruff, mypy pass; contracts tests, typecheck, build pass; drift check passes.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-019.md` is complete and honest with a linear-scan observation.

---

## 9. Privacy and security requirements

- Evidence text is job-scoped user data: never logged, never in metrics, never in cross-job IDs.
- Stable IDs are one-way hashes but are only unique within a job; do not use them as global identifiers.
- Synthetic fixtures only; no real resume data.
- No network, model, telemetry, or `.env` access.
- Errors name IDs and paths only.

Threats touched: TM-015–TM-020, TM-043–TM-047.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** N/A for model quality. The validator is deterministic; the claim-verification dataset exists but this task does not run a model.
- Quote validation is a linear scan per evidence set. Record a single local observation for 1,000 synthetic evidence items; no target claim.

---

## 11. STOP conditions

Stop and report if:

- A dependency is needed.
- The contract export cannot include the new models without changing the generator.
- A locator or normalization rule is ambiguous in a way that changes pass/fail semantics.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- Docker is unavailable (report container checks `NOT RUN`).
- A secret or `.env` file is encountered. Do not open it.

---

## 12. Report format

Write `reports/implementation/T-019.md`:

```markdown
# Implementation Report - T-019

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Evidence/claim contract
- models, enums, ID derivation, locator rules, versioning

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Python - pass/fail, counts
- TypeScript contracts - pass/fail, counts
- Drift check - pass/fail
- Ruff/mypy - pass/fail
- Structure verifier - pass/fail

## Evaluation gate
N/A - contract/validator foundation. No model accuracy is claimed.

## Performance
Linear-scan observation for 1,000 evidence items (single local run).

## Privacy and security review
No text logging, ID-only errors, synthetic fixtures, no network.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-021 and T-032 are separate tasks and are not authorized by this prompt.
