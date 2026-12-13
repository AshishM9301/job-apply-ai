# T-013A — Component datasets and deterministic metric adapters

**Status:** `READY`
**Type:** Non-AI evaluation foundation
**Dependencies:** T-013 (`VERIFIED`)
**Decisions required:** None. D-031, D-032, and D-036 are accepted.
**Evaluation gate:** N/A for product AI behavior, but this task provides the metric layer later gates depend on.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.8 (NFR-EVAL-*)
3. `EVALS.md` §4, §5, §7 (proposals), §8, §12
4. `ARCHITECTURE.md` §12
5. `PRIVACY.md` §6.5
6. `DECISIONS.md` D-031, D-032, D-036
7. `NOTES.md` T-013A and the evaluation gate matrix
8. `REVIEW.md` §5
9. `reports/implementation/T-013.md` and `reports/reviews/RV-016.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Build the deterministic, unit-tested metric layer and expand the seed datasets to cover every component:

- metric adapters for classification, extraction, retrieval, evidence/claims, structured output, workflow, and routing;
- statistical helpers: Wilson interval for proportions and seeded bootstrap intervals;
- explicit undefined-metric handling (`n=0`, no positives, empty retrieval set);
- component datasets and cards for structured output, questionnaire, gap identification, resume generation, and routing (in addition to the five from T-013);
- dataset integrity re-validation.

No model is called. No prompt is tuned. No E2E workflow, judge, or real-model run.

---

## 3. Hard constraints

1. Deterministic evaluators only. No LLM-as-a-Judge (T-013E), no model, no network.
2. Do not add a dependency. Use the Python standard library (and already-installed packages only if unavoidable; prefer stdlib).
3. Synthetic data only; no real PII or secrets.
4. Do not edit planning documents, `prompts/`, `services/ai/src/**`, `packages/**`, manifests, or the lockfile.
5. Do not run Git write commands.
6. Do not tune anything against `heldout`, `adversarial`, or `canary`.
7. Do not weaken the T-013 validator or its tests.
8. Evaluator outputs must never contain record text; only IDs, rule names, and numeric scores.

---

## 4. Allowed paths

```text
services/ai/evals/datasets/**
services/ai/evals/evaluators/**
services/ai/evals/fixtures/**
services/ai/evals/tests/**
```

Nothing else. Tests live under `services/ai/evals/tests/` (the image does not copy `evals`; run them through the bind mount in §7).

---

## 5. Required implementation

### 5.1 Metric contracts

`services/ai/evals/evaluators/`:

- `types.py`:
  - `MetricResult`: `name`, `value` (float or `None`), `n`, `ci` (optional tuple), `details` (list of
    `{ exampleId, score, rule? }` only), `undefinedReason` (optional).
  - `UndefinedMetric` exception or an explicit `None` + reason. Choose one and document it.
- `classification.py`:
  - `precision`, `recall`, `f1` for binary and multi-label cases;
  - micro and macro aggregation with explicit label ordering;
  - confusion counts in `details` (aggregate counts only, no text).
- `extraction.py`:
  - field-level exact match with a documented normalization (case, whitespace, punctuation);
  - per-field precision/recall/F1 over sets of extracted items;
  - missing/extra/incorrect field accounting.
- `retrieval.py`:
  - `recall_at_k`, `precision_at_k`, `mrr` given ranked IDs and gold relevant IDs;
  - stable tie handling and duplicate-ID rejection.
- `claims.py`:
  - evidence-supported rate, unsupported rate, verifier false-positive/false-negative rates given
    gold verdicts and predicted verdicts;
  - zero accepted unsupported claims is a blocking metric value, not averaged away.
- `structured.py`:
  - structured-output validity rate and post-repair validity;
  - invalid-accepted count.
- `workflow.py`:
  - completion rate, retry frequency, tool-selection accuracy, budget-violation count, cancellation/
    timeout terminal rate.
- `stats.py`:
  - `wilson_interval(successes, n, confidence=0.95)`;
  - `bootstrap_ci(values, statistic, iterations=1000, seed=<fixed>)` with the seed recorded;
  - input validation (`n > 0`, 0 ≤ successes ≤ n).
- `__init__.py` exporting the public API.

Rules:

- Metric functions are pure and return new objects; no global state.
- n=0, no positive references, or an empty ranking raise `UndefinedMetric` (or return
  `value=None` with a reason) consistently. Never silently return 0 or 1.
- Every metric reports `n`.
- Proportions report Wilson intervals; F1 and latency-like metrics use bootstrap with a recorded seed.
- No metric reads files, environment, network, or models.

### 5.2 Component datasets

Extend `services/ai/evals/datasets/` with at least:

- `structured_output` — valid/invalid JSON fixtures against a contract-shaped target, with expected validity.
- `questionnaire` — questions, evidence snippets, gold answers, and unknown cases.
- `gap_identification` — resume/JD evidence pairs with matched/partial/missing/unknown labels.
- `resume_generation` — evidence sets with required factual fields and allowed bullets, plus unsupported-claim cases.
- `routing` — scenario text with an allowed tool set and the expected tool/decision.

Each dataset:

- version `0.1.0`, at least 6 records, splits where meaningful (at least 2 `heldout`, 1 `adversarial`, 1 `canary`, 1 `regression`);
- a card with a labeling guide, intended use, limitations, and seed-vs-gate statement;
- entries in `registry.json` with hashes and counts.

If a dataset cannot meaningfully have a canary/adversarial record, document the exception in the card, as `injection_security` did.

### 5.3 Hand-computed fixtures

`services/ai/evals/fixtures/metrics/`:

- Small JSON fixtures with predictions and references plus expected metric values, computed by hand and documented (counts written out).
- Cover: perfect, all-wrong, partial, multi-label, empty reference, empty prediction, duplicate retrieval IDs, tie in ranking, zero-supported claims.

### 5.4 Tests

`services/ai/evals/tests/`:

- `test_metrics_classification.py`, `test_metrics_extraction.py`, `test_metrics_retrieval.py`,
  `test_metrics_claims.py`, `test_metrics_structured.py`, `test_metrics_workflow.py`,
  `test_stats.py`, `test_metric_contracts.py`, `test_datasets_extended.py`.

Required cases:

- Each metric matches the hand-computed fixture.
- Undefined cases raise/return the documented result.
- Wilson intervals match known reference values (for example 50/100 → 0.404, 0.596 at 95%).
- Bootstrap is reproducible with the same seed and varies with a different seed.
- Details contain example IDs and scores only; a sentinel text field never appears.
- Every component dataset validates through the T-013 validator and has an adapter.
- A mutated fixture with a bad metric value fails.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Implement metric types, statistics, and adapters.
4. Create hand-computed fixtures.
5. Add the five component datasets and cards; update the registry.
6. Run the T-013 validator on the full corpus.
7. Write the evaluator tests and run them mounted.
8. Run Ruff/mypy on the mounted `evals` tree.
9. Run the existing AI suite (regression).
10. `pnpm run verify:structure` and `git status --short` again.
11. Write `reports/implementation/T-013A.md`.
12. Stop. Do not start T-013B/T-014.

---

## 7. Tests and commands

```powershell
# Dataset validation (T-013 validator)
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m datasets.validate

# Evaluator tests
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test /app/.venv/bin/pytest -p no:cacheprovider evals/tests

# Lint/typecheck the mounted evals tree
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check evals; /app/.venv/bin/mypy evals"

# Existing AI suite
docker run --rm applysmart-ai:test

pnpm run verify:structure
```

If the bind mount is unavailable, stop and report; do not copy `evals` into the image or weaken tests.

---

## 8. Acceptance criteria

1. Every component (resume extraction, JD extraction, retrieval, claim verification, structured output, questionnaire, gap identification, resume generation, routing) has a dataset card and a metric adapter.
2. Metrics match hand-computed fixtures; undefined cases are explicit and tested.
3. Proportions report `n` and Wilson intervals; bootstrap intervals are seeded and reproducible.
4. Evaluator outputs contain IDs and numeric scores only, never record text.
5. The T-013 validator passes on the extended corpus; no real PII.
6. The evaluator test suite passes mounted in the container; Ruff and mypy pass on `evals`.
7. Existing AI tests still pass.
8. The fast suite needs no GPU, network, or model; runtime is recorded.
9. `pnpm run verify:structure` passes.
10. Only allowed paths changed; no Git write command ran.
11. `reports/implementation/T-013A.md` is complete and honest.

---

## 9. Privacy and security requirements

- Synthetic datasets only; no real PII or secrets.
- Metric details are ID + score; no record content.
- No external service, telemetry, or model call.
- No `.env` file is created or read.
- Evaluation artifacts stay in the repository and are not exposed by any API.

Threats touched: TM-043–TM-047; requirements NFR-EVAL-004/008/012.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** This task builds the metric layer; it does not evaluate a model. Do not claim accuracy.
- **Performance:** Record the mounted test-suite runtime. No benchmark claim.

---

## 11. STOP conditions

Stop and report if:

- A dependency is needed.
- The bind mount cannot run.
- A metric cannot be defined unambiguously without a Manager decision (for example macro-averaging over absent labels).
- A dataset cannot satisfy split rules without discarding most records.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- A real PII value or secret is encountered. Do not copy it.

---

## 12. Report format

Write `reports/implementation/T-013A.md`:

```markdown
# Implementation Report - T-013A

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Evaluator inventory
| Metric | Module | Fixture | n handling | CI method |

## Dataset inventory
| Dataset | Version | Records | Splits | SHA-256 |

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Validator - pass/fail
- Evaluator Pytest (mounted) - pass/fail, counts
- Ruff/mypy (evals) - pass/fail
- Existing AI suite - pass/fail, counts
- Structure verifier - pass/fail

## Evaluation gate
N/A - metric layer only. No model accuracy is claimed.

## Privacy and security review
Synthetic provenance, ID-only details, no network, no secrets.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-013B and T-014 are separate tasks and are not authorized by this prompt.
