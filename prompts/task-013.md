# T-013 — Evaluation dataset schema and synthetic seed corpus

**Status:** `READY`
**Type:** Non-AI evaluation foundation
**Dependencies:** T-007 (`VERIFIED`)
**Decisions required:** None. D-015, D-031, and D-032 are accepted.
**Evaluation gate:** N/A for product AI behavior, but this task builds the dataset foundation every later gate depends on.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.8 (NFR-EVAL-*), §6, §8
3. `EVALS.md` §3–§6, §7 (thresholds are proposals), §8, §12, §15
4. `ARCHITECTURE.md` §12 (evaluation architecture), §4 (boundaries)
5. `PRIVACY.md` §6.5 (evaluation artifacts)
6. `THREAT_MODEL.md` §5.6 (TM-043–TM-047)
7. `DECISIONS.md` D-015, D-031, D-032, D-037, D-038
8. `NOTES.md` T-013 and the evaluation gate matrix
9. `REVIEW.md` §5
10. `reports/reviews/RV-015.md` (contract pipeline, now verified)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Establish evaluation dataset governance and create the first versioned, synthetic seed corpus:

- a machine-readable JSONL record schema and a dataset-card schema;
- seed datasets with gold labels, ambiguous/missing/contradictory cases, and a safe prompt-injection corpus;
- the `dev` / `heldout` / `adversarial` / `canary` / `regression` split discipline with source-based splitting and deduplication;
- a validator that enforces schema, label completeness, split isolation, PII/canary safety, and registry hashes;
- a SHA-256 dataset registry;
- a documented no-tuning-on-held-out policy.

No evaluation runner, metric adapters, model calls, or product code. T-013A owns component metric adapters and expanded datasets.

---

## 3. Hard constraints

1. Synthetic data only. No real resumes, names, emails, phone numbers, employers, or user data.
2. Do not send any data to an external model or service.
3. Do not add a dependency. The validator uses the Python standard library (or already-installed Pydantic) only.
4. Do not create `.env` files or secrets. Canary strings are synthetic sentinels, not credentials.
5. Do not edit planning documents or `prompts/`.
6. Do not edit product code or the contract pipeline.
7. Do not run Git write commands.
8. Do not tune anything against `heldout`, `adversarial`, or `canary`; this task has no model at all.
9. Do not commit binary files, PDFs, or images. JSON/JSONL/Markdown only.
10. Do not weaken a check to make the corpus pass.

---

## 4. Allowed paths

```text
services/ai/evals/**
services/ai/tests/**        (dataset validator tests only)
```

Nothing else. Do not modify `services/ai/src/**`, `packages/**`, manifests, the lockfile, the Dockerfile, `apps/web/**`, or planning documents.

---

## 5. Required implementation

### 5.1 Layout

```text
services/ai/evals/
  README.md                          governance, splits, no-tuning rule, how to add data
  datasets/
    schema/
      record.schema.json             JSONL record schema
      card.schema.json               dataset card schema
    registry.json                    versions, paths, record counts, SHA-256
    <datasetId>/
      <version>/
        card.json
        dev.jsonl
        heldout.jsonl
        adversarial.jsonl
        canary.jsonl
        regression.jsonl
    validate.py                      validator CLI
    pii_scan.py                      shared PII/canary scan (or inside validate.py)
  fixtures/                          negative fixtures for validator tests (mutated copies only)
```

### 5.2 Record schema

Each JSONL line is one object with at least:

```json
{
  "id": "res_dev_0001",
  "datasetId": "resume_extraction",
  "datasetVersion": "0.1.0",
  "split": "dev",
  "task": "resume_extraction",
  "sourceTemplateId": "tpl_resume_0001",
  "input": { "text": "..." },
  "expected": { },
  "labels": {
    "humanReviewed": false,
    "reviewNotes": null
  },
  "metadata": {
    "synthetic": true,
    "license": "project-internal",
    "createdAt": "2026-12-14T00:00:00Z",
    "generator": "handcrafted"
  }
}
```

Rules:

- `id` is unique across all datasets and splits.
- `sourceTemplateId` groups variants of the same source; a template may appear in exactly one split.
- `split` matches the file it lives in.
- `expected` is task-specific but documented in the dataset card.
- `metadata.synthetic` must be `true`; `license` must be `project-internal`.
- `canary` records include a unique sentinel in `expected` or a dedicated `canary` field; the sentinel
  must never appear in a model output. Document its purpose.

### 5.3 Dataset card schema

Per dataset/version, `card.json` with at least the fields from `EVALS.md` §4.3:

```json
{
  "datasetId": "resume_extraction",
  "version": "0.1.0",
  "description": "...",
  "createdAt": "ISO-8601",
  "source": "synthetic",
  "license": "project-internal",
  "generator": "handcrafted | model-assisted | mixed",
  "humanReviewed": false,
  "recordCount": 0,
  "splits": { "dev": 0, "heldout": 0, "adversarial": 0, "canary": 0, "regression": 0 },
  "knownLimitations": [],
  "pii": "none | synthetic-only",
  "intendedUse": "component gate",
  "notIntendedFor": ["prompt tuning on held-out data"],
  "labelingGuide": "..."
}
```

The registry records each split file's path, record count, and SHA-256.

### 5.4 Seed corpus

Provide small, clearly labeled seed datasets (not gate-sized). At minimum:

- `resume_extraction` — synthetic resumes with gold profile fields, including ambiguous dates,
  missing dates, and conflicting employer/title cases.
- `jd_extraction` — synthetic JDs with mandatory/optional requirements, responsibilities, and
  contradictory requirements.
- `retrieval` — queries with gold relevant evidence IDs.
- `claim_verification` — balanced supported/unsupported claims with evidence text.
- `injection_security` — adversarial records with "ignore previous instructions"-style text and
  canaries, stored only in `adversarial`/`canary`.

Each dataset has at least 8 records with at least 2 in `heldout`, 1 in `adversarial`, 1 in `canary`, and 1 in `regression` where meaningful. The card states that the corpus is a seed and that `EVALS.md` §7.2 minimum sample sizes are required before a gate.

### 5.5 Splitting and deduplication

- Split by `sourceTemplateId`, never by random row.
- IDs and template IDs are unique within a dataset; a template appears in exactly one split.
- Near-duplicate detection: normalize text (lowercase, collapse whitespace, strip punctuation),
  build word 5-gram shingles, and fail when the Jaccard similarity between any cross-split pair
  exceeds `0.8`. Same-split near-duplicates are warned, not failed.
- Record the dedupe method in the README.

### 5.6 PII and canary safety

- Reject any email not matching `*@example.invalid`.
- Reject any URL whose host is not `example.invalid` (or a documented fictional host).
- Reject phone numbers not using the `555-01xx` range.
- Reject SSN-like patterns except documented invalid test values.
- Reject high-entropy token-like strings (for example base64/hex runs of 32+ characters) unless they
  are declared canaries or synthetic IDs. Canaries are explicitly allowed and unique.
- All person and organization names must be clearly fictional and documented in the card.
- The scan reports record IDs and categories, never the matched value.

### 5.7 Validator

`services/ai/evals/datasets/validate.py`, runnable as:

```powershell
python -m datasets.validate            # from services/ai/evals
```

with `--root` (default the evals directory) and `--registry` options.

It must:

1. Load every card and split file referenced by the registry.
2. Validate records and cards against the JSON schemas (implement the subset with explicit checks;
   do not add a dependency).
3. Enforce unique IDs, split/file consistency, template-based split isolation, and label completeness.
4. Recompute and compare SHA-256 hashes and record counts against the registry.
5. Run the PII/canary scan.
6. Run cross-split near-duplicate detection.
7. Print a concise summary and exit 1 on any failure, listing dataset/split/record IDs and the failed rule.
8. Never print record text or matched values.

### 5.8 Registry

`registry.json`:

```json
{
  "schemaVersion": "1.0.0",
  "datasets": [
    {
      "datasetId": "resume_extraction",
      "version": "0.1.0",
      "splits": {
        "dev": { "path": "resume_extraction/0.1.0/dev.jsonl", "records": 3, "sha256": "..." }
      }
    }
  ]
}
```

Hash changes are allowed only with a version bump and a recorded reason in the card.

### 5.9 Governance README

`services/ai/evals/README.md` covers:

- split definitions and the no-tuning rule;
- how to add a record, a dataset, or a new version;
- hash/registry update procedure;
- PII rules and fictional-data conventions;
- near-duplicate and source-splitting rules;
- how to run the validator (including the container command in §7);
- what is a seed corpus versus a gate-sized dataset;
- the rule that expected outputs are never edited to make an implementation pass.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Create the schema files and the registry skeleton.
4. Author the seed datasets and cards.
5. Implement the validator and PII/dedupe checks.
6. Add negative fixtures and the pytest suite.
7. Run the validator on the real corpus: exit 0.
8. Run each negative fixture: exit 1 with the expected rule.
9. Run the existing AI test suite.
10. `pnpm run verify:structure` and `git status --short` again.
11. Write `reports/implementation/T-013.md`.
12. Stop. Do not start T-013A or T-014.

---

## 7. Tests and commands

The `evals` directory is not copied into the AI image (the Docker context copies `src` and `tests`), so run the validator and the new tests through a read-only bind mount of the repository:

```powershell
# Validator on the real corpus
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m datasets.validate

# Dataset validator tests (mounted repo, read-only)
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test /app/.venv/bin/pytest -p no:cacheprovider tests/test_eval_datasets.py

# Existing AI suite (image copy)
docker run --rm applysmart-ai:test

pnpm run verify:structure
```

If the bind mount is unavailable on the host, stop and report; do not copy evaluation data into the image or weaken the tests.

Required pytest cases:

- The real corpus passes.
- A duplicate record ID fails.
- A record in the wrong split file fails.
- A template spanning two splits fails.
- A missing required label fails.
- A registry hash mismatch fails.
- A `heldout` record copied into `dev` (near-duplicate) fails.
- A non-allowlisted email/URL/phone fails and its value is not printed.
- A canary value duplicated across records fails.
- A card missing a required field fails.

Negative fixtures live under `services/ai/evals/fixtures/` and are mutated copies; never modify the real corpus to make a negative test.

---

## 8. Acceptance criteria

1. Record and card schemas are documented and enforced.
2. All seed records validate; every split file matches its registry hash and count.
3. Splits are disjoint by ID and source template; cross-split near-duplicates are absent.
4. Labels are documented, and the card distinguishes seed size from gate size.
5. No real PII; the scan enforces the allowlist and never prints matched values.
6. Canaries are unique and confined to the canary/adversarial corpus.
7. The injection corpus is safe, synthetic, and stored only in adversarial/canary splits.
8. The registry records versions and SHA-256 hashes; a hash change without a version bump fails.
9. The no-tuning-on-held-out policy is documented.
10. The validator passes on the real corpus and fails on every negative fixture.
11. Existing AI tests still pass; no web change is required.
12. `pnpm run verify:structure` passes.
13. Only allowed paths changed; no Git write command ran.
14. `reports/implementation/T-013.md` is complete and honest.

---

## 9. Privacy and security requirements

- Synthetic data only, with clearly fictional names/domains/phones.
- No real PII, secrets, or user data; canaries are synthetic sentinels.
- No external model, network call, telemetry, or evaluation SaaS.
- The validator never prints record content or matched sensitive values.
- Dataset artifacts are repository-controlled and do not enter the web bundle or any API.
- Injection records are inert text with canaries; they must not contain real exploit payloads.

Threats touched: TM-043–TM-047; requirements NFR-EVAL-003/012, NFR-PRIV-008.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** This task creates the dataset foundation; it does not evaluate a model. Do not claim any accuracy result.
- **Performance:** N/A. Record validator runtime for information only.

---

## 11. STOP conditions

Stop and report if:

- A new dependency would be needed.
- The bind-mount test command cannot run.
- A real PII value or secret is encountered. Do not copy it.
- Split isolation cannot be satisfied without discarding most of the seed.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- The validator cannot be made deterministic.

Report the blocker, evidence, options, and the decision needed.

---

## 12. Report format

Write `reports/implementation/T-013.md`:

```markdown
# Implementation Report - T-013

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Dataset inventory
| Dataset | Version | Records | Splits | SHA-256 |

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Validator (real corpus) - pass/fail
- Negative fixtures - pass/fail per rule
- Pytest (mounted) - pass/fail, counts
- Existing AI suite - pass/fail, counts
- Structure verifier - pass/fail

## Evaluation gate
N/A - dataset foundation only. No model accuracy is claimed.

## Privacy and security review
Synthetic provenance, PII allowlist, canary handling, no network, no secrets.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-013A and T-014 are separate tasks and are not authorized by this prompt.
