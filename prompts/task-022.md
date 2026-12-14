# T-022 — JD schema v1 and requirement normalizer

**Status:** `READY`
**Type:** Non-AI contract/validator foundation
**Dependencies:** T-007 (`VERIFIED`), T-019 (`VERIFIED`)
**Decisions required:** None. D-006 is accepted.
**Evaluation gate:** N/A for model quality; normalization is deterministic.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.6 (FR-JD-001–004), §4.7 (FR-GAP-002), §5.2 (NFR-SEC-008)
3. `EVALS.md` §4.4, §5, §7.2 (JD-extraction thresholds as proposals)
4. `ARCHITECTURE.md` §9.3, §10 (retrieval boundary), §6 (contracts)
5. `PRIVACY.md` §2, §4.1, §6.4
6. `THREAT_MODEL.md` §5.3
7. `DECISIONS.md` D-006, D-024, D-031
8. `NOTES.md` T-022
9. `REVIEW.md` §5
10. `reports/reviews/RV-027.md` (evidence contract), `RV-028.md` (resume contract)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Define the structured job description v1 and a deterministic requirement/skill normalizer:

- role title, company, and requirement items classified as mandatory, optional, responsibility, or qualification;
- verbatim source quotes for every item;
- a versioned alias map that maps surface forms to canonical skills without inventing requirements;
- ambiguity flags for hedged or contradictory classification;
- a validator that rejects unsupported quotes, invented skills, duplicate IDs, and unsupported role/company fields;
- contract export and Zod/TypeScript generation;
- synthetic fixtures and tests.

No JD extraction workflow (T-031), no retrieval engine (T-032), no model call.

---

## 3. Hard constraints

1. No dependency beyond what is installed.
2. Do not call a model or provider.
3. Do not log JD text. Results carry requirement IDs, field paths, counts, and alias-map versions only.
4. Do not edit planning documents or `prompts/`.
5. Do not run Git write commands.
6. Do not read or modify `.env`.
7. Do not implement retrieval ranking or Gap Finder logic.
8. Do not hand-edit generated contracts.

---

## 4. Allowed paths

```text
services/ai/src/schemas/**
services/ai/src/validators/**
services/ai/src/retrieval/**     (alias data only)
packages/contracts/**
services/ai/tests/**
```

Nothing else. `scripts/generate-contracts.ps1` may be executed but not modified.

---

## 5. Required implementation

### 5.1 Models

`services/ai/src/schemas/job_description.py`:

```python
class RequirementKind(StrEnum):
    MANDATORY = "mandatory"
    OPTIONAL = "optional"
    RESPONSIBILITY = "responsibility"
    QUALIFICATION = "qualification"

class NormalizedSkill(ContractModel):
    canonical: str
    matched_alias: str

class JdRequirement(ContractModel):
    id: str                       # req_<16 hex>, unique
    kind: RequirementKind
    source_quote: str             # verbatim JD text, non-empty, bounded
    skills: list[NormalizedSkill] = []
    ambiguous: bool = False
    ambiguity_reasons: list[str] = []

class JobDescription(ContractModel):
    schemaVersion: Literal["1.0.0"] = "1.0.0"
    role_title: str | None = None
    company: str | None = None
    requirements: list[JdRequirement] = []
    warnings: list[str] = []
```

Rules:

- All four kinds live in `requirements`; the UI groups by `kind`.
- `source_quote` preserves the original text (no rewriting) and is bounded (for example 2,000 chars).
- `skills` are unique by canonical name per requirement.
- Optional fields are `None`/absent, never `""` or placeholders (`N/A`, `unknown`).
- `id` is `req_` + 16 hex of SHA-256 over canonical JSON `{kind, normalizedQuote}`; identical items get identical IDs and duplicates are rejected.

### 5.2 Alias map

`services/ai/src/retrieval/skill_aliases.json`:

```json
{
  "version": "1.0.0",
  "skills": {
    "python": ["py", "python3"],
    "postgresql": ["postgres", "psql"],
    "machine learning": ["ml"],
    "javascript": ["js"],
    "typescript": ["ts"]
  }
}
```

- At least 20 common skills; no proprietary/company-specific entries.
- Aliases are lowercase; the canonical names are lowercase.
- Loading is cached and deterministic; the file's version is recorded in validation results.
- An alias must not be a common word that would produce false positives (for example do not map `go` without context; document any ambiguity).

### 5.3 Normalizer

`services/ai/src/validators/skills.py`:

```python
def normalize_text(text: str) -> str
def match_skills(text: str, alias_map: AliasMap) -> list[NormalizedSkill]
```

- Normalize with NFKC, lowercase, collapse whitespace, and strip punctuation at token boundaries.
- Match longest aliases first (multi-word before single-word), at token boundaries (not inside another word).
- Return canonical + the alias that matched, sorted by canonical name.
- Never add a skill that is not textually present.

### 5.4 Validator

`services/ai/src/validators/job_description.py`:

```python
class JdValidation(ContractModel):
    valid: bool
    alias_map_version: str
    unsupported_quote_ids: list[str]
    invented_skill_paths: list[str]
    unsupported_field_paths: list[str]
    duplicate_requirement_ids: list[str]
    contradictory_requirement_ids: list[str]
    ambiguous_requirement_ids: list[str]
    warnings: list[str]

def validate_job_description(jd: JobDescription, source_text: str, alias_map: AliasMap) -> JdValidation
```

Checks:

1. Each `source_quote` must be a substring of `source_text` after the documented normalization; the model keeps the original quote. Otherwise `unsupported_quote_ids`.
2. Each `NormalizedSkill.matched_alias` must appear in that requirement's quote and map to its canonical name. Otherwise the requirement path is `invented_skill_paths`.
3. `role_title` and `company`, when present, must appear in `source_text`; otherwise `unsupported_field_paths`.
4. Duplicate requirement IDs → `duplicate_requirement_ids` (fail).
5. Contradiction: the same canonical skill appears as both `mandatory` and `optional` (across requirements) → `contradictory_requirement_ids` (warning, not invalid).
6. Ambiguity heuristics (flag, do not fail):
   - a `mandatory` quote containing `nice to have`, `preferred`, `plus`, `bonus`, or `a plus`;
   - a `mandatory` quote containing `not required`;
   - an `optional` quote containing `must` or `required`.
   Record reasons in `ambiguity_reasons`.
7. `valid` is false only for unsupported quotes, invented skills, unsupported fields, or duplicate IDs.
8. Never include quote text in the result.

### 5.5 Contract export

- Add `JobDescription` to `TOP_LEVEL_CONTRACTS`.
- Regenerate the JSON Schema and Zod/TypeScript artifacts.
- Add a short JD contract section to `packages/contracts/README.md`.

### 5.6 Fixtures

Under `services/ai/tests/fixtures/contracts/`:

- `valid/JobDescription.valid.json`
- `invalid/JobDescription.unknown_field.json`
- `invalid/JobDescription.bad_kind.json`

Under `services/ai/tests/fixtures/jd/`:

- source text plus a valid JD;
- contradictory JD (same skill mandatory + optional);
- invented skill (canonical not supported by the quote);
- unsupported quote (not in source);
- ambiguous mandatory quote ("nice to have");
- duplicate requirement IDs.

All synthetic, with fictional companies and roles.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Create the alias map and normalizer with tests.
4. Create the JD models and validator.
5. Add the export and regenerate contracts.
6. Add fixtures and Python tests.
7. Add TypeScript contract tests.
8. Run the AI container suite, Ruff, and mypy.
9. Run contracts test/typecheck/build and the drift check.
10. `pnpm run verify:structure` and `git status --short` again.
11. Write `reports/implementation/T-022.md`.
12. Stop. Do not start T-023 or T-031.

---

## 7. Tests and commands

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
pnpm --filter @applysmart/contracts test
pnpm --filter @applysmart/contracts typecheck
pnpm --filter @applysmart/contracts build

pnpm run verify:structure
```

Required Python tests:

- alias map version present; deterministic ordering; multi-word longest match; token-boundary match; case/punctuation; unknown term → none.
- mandatory/optional/responsibility/qualification classification preserved.
- source quote preserved exactly and verified against the source.
- contradictory skill classification flagged.
- invented skill (not in quote) flagged.
- unsupported quote flagged.
- unsupported role/company flagged.
- ambiguity heuristic fires on "nice to have" in a mandatory quote.
- duplicate requirement IDs flagged.
- unknown field / bad enum rejected.
- stable requirement IDs: same quote+kind → same ID; different → different.
- sentinel JD text never appears in results, errors, or logs.
- contract round-trip and Zod fixture acceptance/rejection on the TS side.

---

## 8. Acceptance criteria

1. The JD contract is canonical, exported, and drift-checked.
2. Mandatory, optional, responsibility, and qualification items are represented distinctly.
3. Every requirement keeps a verbatim source quote that is validated against the source.
4. Alias mapping is versioned, deterministic, and textually grounded; no requirement or skill is invented.
5. Contradictions and hedged classifications are flagged with reasons.
6. Duplicate IDs and unsupported fields fail.
7. Unknown fields are rejected on both Pydantic and Zod sides.
8. Results contain IDs, paths, counts, and the alias-map version only, never JD text.
9. Python suite, Ruff, mypy pass; contracts tests/typecheck/build pass; drift check passes.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-022.md` is complete and honest with a normalization observation.

---

## 9. Privacy and security requirements

- JD text is job-scoped user data: never logged, never in metrics or errors.
- Results carry requirement IDs, field paths, and counts only.
- Synthetic fixtures with fictional companies/roles.
- No network, model, telemetry, or `.env` access.
- Alias data is static and contains no personal data.

Threats touched: TM-015–TM-020, TM-043–TM-047.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** N/A. No model is called; the JD-extraction eval is T-031.
- Normalization is linear in text length and alias count. Record one local observation for a synthetic 50 KB JD; no target.

---

## 11. STOP conditions

Stop and report if:

- A dependency is needed.
- An alias would create unacceptable false positives and needs a product decision.
- Contract export cannot include the model without changing the generator.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- Docker is unavailable (report container checks `NOT RUN`).
- A secret or `.env` file is encountered. Do not open it.

---

## 12. Report format

Write `reports/implementation/T-022.md`:

```markdown
# Implementation Report - T-022

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## JD contract
- models, kinds, ID rule, alias-map version, ambiguity rules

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
N/A - contract/normalizer foundation. No model accuracy is claimed.

## Performance
Normalization observation for a synthetic 50 KB JD (single run).

## Privacy and security review
No text logging, ID/path-only results, synthetic fixtures, no network.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-023 and T-031 are separate tasks and are not authorized by this prompt.
