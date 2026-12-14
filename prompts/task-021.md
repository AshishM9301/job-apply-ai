# T-021 — Resume schema v1 and validators

**Status:** `READY`
**Type:** Non-AI contract/validator foundation
**Dependencies:** T-007 (`VERIFIED`), T-019 (`VERIFIED`)
**Decisions required:** None. D-006 is accepted.
**Evaluation gate:** N/A for model quality; the validators are deterministic.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.5 (FR-RESUME-001–005), §4.9 (FR-GEN-003/004), §5.2 (NFR-SEC-008)
3. `EVALS.md` §4.4, §5, §7.2 (resume-extraction thresholds as proposals)
4. `ARCHITECTURE.md` §9.3 (evidence and claim ledger), §6 (contracts)
5. `PRIVACY.md` §2, §4.1, §6.4
6. `THREAT_MODEL.md` §5.3
7. `DECISIONS.md` D-006, D-024, D-031
8. `NOTES.md` T-021
9. `REVIEW.md` §5
10. `reports/reviews/RV-027.md` (evidence contract)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Define the structured resume profile v1 with evidence references, and deterministic validators that:

- reject unknown fields and placeholder values;
- preserve employers, titles, degrees, certifications, and dates exactly as sourced;
- keep unknown values `None`/absent rather than invented;
- verify every factual item cites existing evidence whose text supports the value;
- detect invented dates and numerical metrics in generated prose;
- report field paths only, never resume text.

No extraction prompt/workflow (T-030), no UI (T-039).

---

## 3. Hard constraints

1. No dependency beyond what is installed.
2. Do not call a model or the provider.
3. Do not log resume content. Only field paths, IDs, and counts.
4. Do not edit planning documents or `prompts/`.
5. Do not run Git write commands.
6. Do not read or modify `.env`.
7. Do not hand-edit generated contracts.
8. Do not weaken the T-019 evidence validator or the contract pipeline.

---

## 4. Allowed paths

```text
services/ai/src/schemas/**
services/ai/src/validators/**
packages/contracts/**
services/ai/tests/**
```

Nothing else. `scripts/generate-contracts.ps1` may be executed but not modified.

---

## 5. Required implementation

### 5.1 Models

`services/ai/src/schemas/resume.py`:

```python
class PartialDate(ContractModel):
    raw: str                       # exactly as written, bounded
    year: int | None = Field(default=None, ge=1900, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)

class DateRange(ContractModel):
    start: PartialDate | None = None
    end: PartialDate | None = None
    is_current: bool = False

class ContactInfo(ContractModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    links: list[str] = []

class ExperienceItem(ContractModel):
    company: str
    title: str
    location: str | None = None
    dates: DateRange = DateRange()
    bullets: list[str] = []
    evidence_ids: list[str] = []

class EducationItem(ContractModel):
    institution: str
    degree: str | None = None
    field_of_study: str | None = None
    dates: DateRange = DateRange()
    evidence_ids: list[str] = []

class SkillItem(ContractModel):
    name: str
    evidence_ids: list[str] = []

class ProjectItem(ContractModel):
    name: str
    description: str | None = None
    url: str | None = None
    evidence_ids: list[str] = []

class CertificationItem(ContractModel):
    name: str
    issuer: str | None = None
    date: PartialDate | None = None
    evidence_ids: list[str] = []

class ResumeProfile(ContractModel):
    schemaVersion: Literal["1.0.0"] = "1.0.0"
    contact: ContactInfo = ContactInfo()
    summary: str | None = None
    experience: list[ExperienceItem] = []
    education: list[EducationItem] = []
    skills: list[SkillItem] = []
    projects: list[ProjectItem] = []
    certifications: list[CertificationItem] = []
    warnings: list[str] = []
```

Rules:

- Optional text is `None` or absent, never `""`, `"N/A"`, `"unknown"`, or `"not provided"`. A model validator or the resume validator must reject those placeholder values.
- Strings are stripped and bounded (document the maxima, for example 500 for fields and 2,000 for bullets/summary).
- `evidence_ids` are unique per item.
- `PartialDate`: `month`/`day` require `year`; `day` requires `month`; if components are present they must be consistent with `raw` (for example the year appears in `raw`). No date is inferred from another field.
- `DateRange`: `is_current=True` requires `end is None`; `end` without `start` is allowed only with a warning.
- Lists preserve source order.

### 5.2 Validators

`services/ai/src/validators/resume.py`:

```python
class ResumeValidation(BaseModel):
    valid: bool
    missing_evidence_paths: list[str]
    dangling_evidence_ids: list[str]
    unsupported_date_paths: list[str]
    unsupported_fact_paths: list[str]
    invented_metric_paths: list[str]
    empty_or_placeholder_paths: list[str]
    warnings: list[str]

def validate_resume(
    profile: ResumeProfile,
    evidence: Mapping[str, EvidenceItem],
    sources: Mapping[str, str],
) -> ResumeValidation
```

Rules (all results contain paths/IDs only):

1. Every cited evidence ID exists in `evidence`; missing ones are dangling.
2. Every non-null factual field or item (`company`, `title`, `institution`, `degree`, `certification name`, dates) has at least one evidence ID; otherwise record the field path as missing evidence.
3. Company, title, institution, degree, certification name, and date `raw` must be found in at least one cited evidence text after the documented normalization (reuse the T-019 normalization). Otherwise record an unsupported path.
4. Date components must not contradict `raw` and must not be invented: a component not present in `raw` is a warning, and a date `raw` absent from the evidence is unsupported.
5. Numerical metrics in `summary` and `bullets` (percentages, currency, multipliers such as `3x`, counts with separators, `N+`) must appear in at least one cited evidence text. Otherwise record `invented_metric_paths`. Years (1900–2100) and ordinary list numbers are not metrics; document the regex.
6. `""`, `"N/A"`, `"unknown"`, `"not provided"`, `"-"` in optional fields → `empty_or_placeholder_paths`.
7. Warnings (non-blocking): overlapping experience ranges, `end` without `start`, duplicate employer+title, optional field without evidence.
8. `valid` is false if any of: dangling evidence, missing evidence, unsupported date, unsupported fact, invented metric, empty/placeholder.

Do not reuse or duplicate the T-019 ledger validator internals; compose with the `EvidenceItem` model.

### 5.3 Contract export

- Add `ResumeProfile` to `TOP_LEVEL_CONTRACTS` (the only new top-level envelope; items are `$defs`).
- Regenerate the JSON Schema and Zod/TypeScript artifacts.
- Add a short resume contract section to `packages/contracts/README.md` (models, versioning).

### 5.4 Fixtures

Under `services/ai/tests/fixtures/contracts/` (shared by both suites):

- `valid/ResumeProfile.valid.json` (with experience, education, skills, one project, one certification, and a null/unknown field)
- `invalid/ResumeProfile.unknown_field.json`
- `invalid/ResumeProfile.empty_optional.json`
- `invalid/ResumeProfile.bad_date.json`

Under `services/ai/tests/fixtures/resume/`:

- source text + evidence index + a profile where every fact is supported;
- a profile with a fabricated employer;
- a profile with an invented metric bullet;
- a profile with a dangling evidence ID;
- a profile with a missing evidence reference.

All synthetic with fictional names and `example.invalid` contacts.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Implement the resume models and validators.
4. Add the export and regenerate contracts.
5. Add fixtures and Python tests.
6. Add TypeScript contract tests.
7. Run the AI container suite, Ruff, mypy.
8. Run contracts test/typecheck/build and the drift check.
9. `pnpm run verify:structure` and `git status --short` again.
10. Write `reports/implementation/T-021.md`.
11. Stop. Do not start T-022 or T-030.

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

- valid fixture round-trips (`model_dump_json` → `model_validate_json`);
- unknown field rejected;
- empty/placeholder optional rejected;
- null/absent unknown stays `None`;
- exact date `raw` preserved; bad date components rejected/flagged;
- fabricated employer/title/degree/date flagged;
- invented metric flagged; a metric present in evidence passes;
- dangling evidence ID flagged;
- missing evidence reference flagged;
- every list item can reference evidence;
- sentinel resume text never appears in validation results, errors, or logs;
- contract round-trip and Zod fixture acceptance/rejection on the TS side.

---

## 8. Acceptance criteria

1. The resume schema is canonical, exported, and drift-checked.
2. Unknown fields and empty/placeholder values are rejected.
3. Unknown facts stay `None`/absent; no value is inferred.
4. Dates, employers, titles, degrees, and certifications preserve source text.
5. Every factual item can reference evidence; dangling or missing references fail.
6. Fabricated dates/facts and invented metrics are detected.
7. Results contain field paths and IDs only, never resume text.
8. Python suite, Ruff, mypy pass; contracts tests/typecheck/build pass; drift check passes.
9. `pnpm run verify:structure` passes.
10. Only allowed paths changed; no Git write command ran.
11. `reports/implementation/T-021.md` is complete and honest with a linear-validation observation.

---

## 9. Privacy and security requirements

- Resume content is job-scoped user data: never logged, never in metrics, never in errors.
- Validation results carry field paths, IDs, and counts only.
- Synthetic fixtures with fictional entities and `example.invalid` contacts.
- No network, model, telemetry, or `.env` access.
- Do not weaken the T-019 evidence checks.

Threats touched: TM-015–TM-020, TM-043–TM-047.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** N/A. No model is called; the resume-extraction eval is T-030.
- Validation is linear in items and evidence citations. Record one local observation for a synthetic 200-item profile; no target.

---

## 11. STOP conditions

Stop and report if:

- A dependency is needed.
- A date/normalization rule is ambiguous in a way that changes pass/fail semantics.
- Contract export cannot include the model without changing the generator.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- Docker is unavailable (report container checks `NOT RUN`).
- A secret or `.env` file is encountered. Do not open it.

---

## 12. Report format

Write `reports/implementation/T-021.md`:

```markdown
# Implementation Report - T-021

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Resume contract
- models, versioning, null/placeholder rules, date rules, metric rules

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
Linear-validation observation for a 200-item synthetic profile (single run).

## Privacy and security review
No text logging, path/ID-only results, synthetic fixtures, no network.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-022 and T-030 are separate tasks and are not authorized by this prompt.
