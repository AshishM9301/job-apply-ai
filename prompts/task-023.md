# T-023 — PII minimization and redaction preprocessor

**Status:** `READY`
**Type:** Non-AI security/privacy foundation
**Dependencies:** T-019 (`VERIFIED`), T-021 (`VERIFIED`), T-022 (`VERIFIED`)
**Decisions required:** None
**Evaluation gate:** N/A for model quality; the redactor is deterministic.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.1 (NFR-PRIV-001–012), §5.2 (NFR-SEC-008)
3. `PRIVACY.md` §4.1, §6.4, §8.2, §12
4. `ARCHITECTURE.md` §9.2 (prompt assembly), §11 (inference guardrails)
5. `THREAT_MODEL.md` §5.3 (input and model behavior)
6. `DECISIONS.md` D-011, D-017, D-024
7. `NOTES.md` T-023
8. `REVIEW.md` §5
9. `reports/reviews/RV-027.md`, `RV-028.md`, `RV-030.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Implement a deterministic, configurable preprocessor that removes direct identifiers from text before inference while preserving professional facts:

- email, phone, URL/link, and postal-address redaction;
- a versioned policy with category toggles and fixed placeholders;
- counts per category (never matched values);
- idempotent behavior;
- documented false-positive limits;
- synthetic fixtures and tests.

No ML/NER, no reversible mapping, no OCR, and **no claim that the output is anonymous**. This is minimization, not anonymization.

---

## 3. Hard constraints

1. No dependency beyond what is installed; use the standard library (`re`).
2. Do not call a model.
3. Never log, return, or store a matched PII value. Only counts and placeholders.
4. No reversible mapping or key.
5. Do not edit planning documents or `prompts/`.
6. Do not run Git write commands.
7. Do not read or modify `.env`.
8. Do not claim anonymization or zero-knowledge processing.
9. Do not weaken an existing test.

---

## 4. Allowed paths

```text
services/ai/src/security/**
services/ai/tests/**
```

Nothing else.

---

## 5. Required implementation

### 5.1 Policy and result

`services/ai/src/security/redaction.py`:

```python
class RedactionCategory(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    URL = "url"
    ADDRESS = "address"

class RedactionPolicy(ContractModel):
    version: Literal["1.0.0"] = "1.0.0"
    redact_email: bool = True
    redact_phone: bool = True
    redact_url: bool = True
    redact_address: bool = True
    placeholders: dict[RedactionCategory, str] = {
        RedactionCategory.EMAIL: "[EMAIL]",
        RedactionCategory.PHONE: "[PHONE]",
        RedactionCategory.URL: "[URL]",
        RedactionCategory.ADDRESS: "[ADDRESS]",
    }

class RedactionResult(ContractModel):
    text: str
    counts: dict[RedactionCategory, int]
    policy_version: str
```

Rules:

- Placeholders are validated to be non-empty, bounded, and distinct.
- `counts` includes every category with its count (zero allowed).
- The result contains no matched value and no mapping.

### 5.2 Redaction function

```python
def redact(text: str, policy: RedactionPolicy = RedactionPolicy()) -> RedactionResult
```

- Apply matches in priority order and non-overlapping: URL, email, address, phone
  (a URL may contain `@` and digits; an address may contain a phone-like number).
- Email: standard address pattern.
- URL: `http(s)://...` and `www....`, including userinfo, paths, and query strings; redact the whole URL.
- Phone: conservative candidate pattern plus a digit-count check (at least 10 digits); avoid years,
  metric values, and version numbers.
- Address: street-number + street-name + suffix (`St`, `Ave`, `Rd`, `Blvd`, `Ln`, `Dr`, `Ct`, `Way`,
  `Pl`, ...) with an optional unit; document that city/state/ZIP lines are not separately targeted.
- Preserve all unmatched text byte-for-byte, including line breaks and whitespace.
- Idempotent: `redact(redact(text).text).text == redact(text).text` because placeholders contain no
  patterns.
- Deterministic: same input + policy → same output.
- Empty input → unchanged, zero counts.
- Unicode input is handled without errors.

### 5.3 Explicit non-goals

Document in the module docstring:

- No NER; names, employers, universities, and uncommon formats may survive.
- No reversible tokenization.
- No guarantee of anonymity; this reduces direct identifiers only.
- Address detection is heuristic and may miss free-form addresses.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Implement the policy, result, and redactor.
4. Add fixtures and tests (§7).
5. Run the AI container suite, Ruff, and mypy.
6. `pnpm run verify:structure` and `git status --short` again.
7. Write `reports/implementation/T-023.md`.
8. Stop. Do not start T-024 or T-030.

---

## 7. Tests and commands

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"
pnpm run verify:structure
```

Required cases:

- email, phone, URL (with and without userinfo), and address each redacted; counts correct.
- multiple occurrences → count per category.
- professional facts preserved exactly: employer, title, dates (`Jan 2020`), skills (`Python`,
  `C++`), metrics (`40%`, `$2M`, `3x`), and version numbers (`2.1.4`).
- false-positive guards: `2020`, `1,000`, `$5M`, `Java 17`, `Acme Corp`, `Example University`.
- URL containing an email-like fragment is redacted once as a URL.
- idempotence: second pass is a no-op.
- policy toggles disable one category only.
- empty, multiline, and Unicode inputs.
- result serialization contains no original email/phone/URL/address value (sentinel test).
- captured logs contain no matched value.
- no reversible mapping exists on the result.

---

## 8. Acceptance criteria

1. Direct identifiers are removed for enabled categories.
2. Professional content is preserved.
3. Redaction is deterministic and idempotent.
4. Counts are per category and contain no values.
5. No PII appears in logs, results, or errors.
6. Policy toggles work and are versioned.
7. False-positive behavior is documented and tested.
8. The module explicitly does not claim anonymization.
9. AI suite, Ruff, mypy pass.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-023.md` is complete and honest with a linear-scan observation.

---

## 9. Privacy and security requirements

- This is a minimization control, not anonymization. Do not claim zero-knowledge or full anonymization.
- Never log or return matched values.
- No network, telemetry, model, or `.env` access.
- Synthetic fixtures only; use `example.invalid` addresses and 555-01xx phones.
- The processor runs before inference and its output is job-scoped.

Threats touched: TM-017 (unsupported claims via unminimized input), TM-020/TM-034 (log leakage), TM-046 (evaluation data PII).

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** N/A. No model is called; no accuracy claim.
- The scan is linear in input length. Record one local observation on a 1 MB synthetic document; no target.

---

## 11. STOP conditions

Stop and report if:

- A dependency (including an NER library) is needed.
- A required false-positive trade-off needs a product decision.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- Docker is unavailable (report container checks `NOT RUN`).
- A real PII value or secret is encountered. Do not copy it.

---

## 12. Report format

Write `reports/implementation/T-023.md`:

```markdown
# Implementation Report - T-023

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Redaction policy
- categories, placeholders, version, documented limits

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Python - pass/fail, counts
- Ruff/mypy - pass/fail
- Structure verifier - pass/fail

## Evaluation gate
N/A - minimization control. No anonymization or model accuracy is claimed.

## Performance
Linear-scan observation for a 1 MB synthetic document (single run).

## Privacy and security review
No value logging, counts only, synthetic fixtures, no network, no reversible mapping.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-024 and T-030 are separate tasks and are not authorized by this prompt.
