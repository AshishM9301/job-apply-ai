# T-015 — Offline evaluation harness and baseline metrics

**Status:** `READY`
**Type:** Non-AI evaluation infrastructure
**Dependencies:** T-013 (`VERIFIED`), T-013A (`VERIFIED`), T-014 (`VERIFIED`)
**Decisions required:** None. D-015, D-032, D-034, D-035, D-036 are accepted.
**Evaluation gate:** This task builds the harness; it does not evaluate model quality. Mock results are never model-quality evidence.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.3, §5.8 (NFR-EVAL-*), §6
3. `EVALS.md` §3–§6, §7 (proposals), §8, §9, §11, §12
4. `ARCHITECTURE.md` §11, §12
5. `PRIVACY.md` §6.5
6. `THREAT_MODEL.md` §5.6
7. `DECISIONS.md` D-015, D-032, D-034, D-035, D-036
8. `NOTES.md` T-015
9. `REVIEW.md` §5
10. `reports/reviews/RV-020.md`, `RV-019.md`, `RV-021.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Build a reproducible offline evaluation harness that:

- runs A/B/C strategy variants with the deterministic mock provider (D/E are honest placeholders);
- computes the T-013A metrics over T-013 datasets;
- emits versioned JSON and Markdown reports with full metadata;
- compares against a stored baseline with explicit tolerances;
- runs in CI without a GPU, network, or real model;
- handles failures explicitly instead of reporting fabricated success.

No real-model execution, no judge, no UI, no production prompts.

---

## 3. Hard constraints

1. Mock provider only. Never call Ollama, vLLM, or any real model.
2. Do not present mock results as model quality. Every report carries a prominent "MOCK PROVIDER — NOT MODEL QUALITY" banner.
3. Do not implement D/E as if they were real graph strategies. They are `NOT RUN` placeholders until T-026/T-035 exist.
4. Do not add a dependency.
5. Do not edit planning documents or `prompts/`.
6. Do not run Git write commands.
7. Do not log or write prompts, messages, model output, or record text into reports. Reports contain IDs, metric values, counts, and metadata only.
8. Do not weaken a check to get a green run.
9. Do not read, print, remove, or modify a `.env` file. A root `.env` currently blocks `pnpm run verify:structure`; report it, do not work around it.

---

## 4. Allowed paths

```text
services/ai/evals/**
reports/benchmarks/**
scripts/**
```

Nothing else. Do not modify `services/ai/src/**`, `apps/web/**`, manifests, the lockfile, or the Dockerfile.

---

## 5. Required implementation

### 5.1 Layout

```text
services/ai/evals/
  harness/
    __init__.py
    metadata.py            run metadata (dataset IDs/versions/hashes, strategy, provider, model, settings, date)
    strategies.py          A/B/C implementations, D/E explicit placeholders
    runner.py              orchestration over dataset records
    report.py              JSON/Markdown report builder and schema
    baseline.py            baseline load/compare/tolerance
    errors.py              typed harness failures
  runners/
    fast.py                CLI entry point
  baselines/
    mock-baseline.json     approved deterministic baseline
  fixtures/
    harness/               tiny synthetic dataset + mock fixture for tests
  tests/
    test_harness_*.py
```

### 5.2 CLI

```powershell
python -m runners.fast --strategy A --dataset <path-or-id> --out reports/benchmarks --baseline evals/baselines/mock-baseline.json --ci
```

Options:

- `--strategy A|B|C|D|E` (repeatable or `--all`),
- `--dataset` (T-013 dataset ID or JSONL path),
- `--limit` (record cap, default all),
- `--out` directory,
- `--baseline` optional baseline path,
- `--ci` exit 1 on a regression or failed run,
- `--json` machine-readable stdout summary.

Exit codes: `0` success (or D/E reported as `NOT RUN` when they are the only strategies), `1` failed run or regression, `2` invalid arguments/configuration.

### 5.3 Strategies

- **A `single_prompt`:** one mock call with a fixed, synthetic prompt template. No retrieval.
- **B `structured_prompt`:** one mock call with `response_schema` set to the expected record schema.
- **C `structured_retrieval`:** select top-k evidence with the T-013A retrieval evaluator/helper, then one structured mock call.
- **D `graph_retrieval`:** explicit placeholder. Do not fabricate a result. Report `NOT RUN` with the reason "T-026 runtime wrapper not implemented".
- **E `graph_retrieval_verification`:** explicit placeholder. Report `NOT RUN` with the reason "T-026/T-035 not implemented".

The strategy interface:

```python
class Strategy(Protocol):
    id: Literal["A", "B", "C", "D", "E"]
    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult: ...
```

`StrategyResult` holds `output`, `usage`, `calls`, `retries`, `latency_ms`, `status` (`ok` / `not_run` / `failed`), and `metrics`.

### 5.4 Metrics

Reuse T-013A evaluators. At minimum per strategy:

- structured-output validity,
- unsupported claim rate and accepted-unsupported count,
- evidence-supported rate where evidence is present,
- retrieval Recall@K (C only),
- input/output/total tokens,
- model calls and retries,
- latency p50/p95 (single local observations),
- run completion rate.

Report `n` per metric and Wilson intervals for proportions.

### 5.5 Report

JSON schema (documented in `report.py`) with:

```json
{
  "schemaVersion": "1.0.0",
  "runId": "...",
  "generatedAt": "ISO-8601",
  "provider": "mock",
  "model": "mock-deterministic",
  "engine": "none",
  "hardware": "n/a",
  "dataset": { "datasetId": "...", "version": "...", "split": "heldout", "sha256": "..." },
  "strategies": [
    { "id": "A", "status": "ok", "n": 0, "metrics": { }, "notes": [] }
  ],
  "baseline": { "path": "...", "withinTolerance": true, "deltas": { } },
  "limitations": ["Mock provider only; not model quality."]
}
```

Markdown summary: the same metadata, a metric table, D/E `NOT RUN` rows, baseline deltas, and limitations. Never include record text.

File names: `reports/benchmarks/EVAL-<yyyyMMdd-HHmmss>-fast-<strategies>.json` and `.md`.

Determinism: metrics must be identical across runs on the same dataset. Timestamps and run IDs may differ; tests freeze or exclude them.

### 5.6 Baseline and regression gate

- The baseline stores per-strategy metric values and dataset identity.
- Compare with tolerances: proportions 0.01 absolute, token/call counts 10% relative, latency 10% (latency is informational unless the baseline records it).
- `--ci` exits 1 when a metric regresses beyond tolerance or a run fails.
- A baseline update requires an explicit `--update-baseline` flag and a recorded reason in the report; never update silently.
- Mock determinism means a correct baseline should show zero deltas.

### 5.7 Failure handling

- Dataset missing/invalid/empty → typed `HarnessError`, report `failed`, exit 1 in `--ci`.
- Provider error → `failed` with the provider error code, no prompt/output in the report.
- Undefined metric → recorded as `null` with the reason, not 0.
- D/E → `not_run`, never `ok` with invented numbers.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` and record the result (it currently fails on the owner root `.env`; do not touch it).
3. Define report metadata and JSON schema.
4. Implement dataset loading and strategy A/B/C.
5. Implement D/E placeholders.
6. Implement metrics, report writer, and baseline comparison.
7. Implement the CLI and `--ci`.
8. Create the tiny harness fixture and the baseline.
9. Write and run tests.
10. Generate a sample report in `reports/benchmarks/`.
11. Run the existing AI suite.
12. `git status --short` again.
13. Write `reports/implementation/T-015.md`.
14. Stop. Do not start T-016 or T-017.

---

## 7. Tests and commands

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test /app/.venv/bin/pytest -p no:cacheprovider evals/tests
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache evals; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache evals"
docker run --rm applysmart-ai:test
pnpm run verify:structure
```

Note: if `reports/benchmarks` output is written through the read-only mount, use a writable temp directory for tests or run the container with the output path writable. Prefer running the CLI with `--out $env:TEMP\...` for tests and commit only the sample report.

Required tests:

- each strategy A/B/C produces a report with expected metric keys and `n`;
- D/E are `not_run` with reasons and no numeric metrics;
- two runs produce identical metrics;
- report JSON validates against the documented schema;
- baseline compare: unchanged → pass; mutated metric beyond tolerance → fail;
- `--ci` exit codes for pass, regression, and failed run;
- empty/invalid dataset → typed failure;
- provider error → failed run;
- sentinel input never appears in the report;
- no network socket is opened (mock provider only).

---

## 8. Acceptance criteria

1. The harness runs A/B/C with the mock provider and records metadata, metrics, `n`, and intervals.
2. D/E are honest `NOT RUN` placeholders with reasons; no fabricated values.
3. Reports are JSON + Markdown with the mock-quality banner and no record text.
4. Baseline comparison and `--ci` regression gating work with documented tolerances.
5. Metrics are deterministic across runs.
6. Failure paths are typed and reported (no silent success).
7. Tests pass mounted; Ruff/mypy pass on `evals`; existing AI suite passes.
8. No real model, network, GPU, or judge is used.
9. `pnpm run verify:structure` passes, or its pre-existing owner `.env` blocker is reported unchanged (do not weaken or bypass it).
10. Only allowed paths changed; no Git write command ran.
11. `reports/implementation/T-015.md` is complete and honest.

---

## 9. Privacy and security requirements

- Synthetic datasets and fixtures only.
- Reports contain no prompts, outputs, record text, or secrets; only IDs, counts, metrics, and metadata.
- No external service, telemetry, or model API.
- Do not read or modify `.env`.
- Baseline files contain metrics only.

Threats touched: TM-043–TM-047, TM-020/TM-034.

---

## 10. Performance and evaluation requirements

- This task builds the harness; no model accuracy is claimed.
- Latency metrics are single local observations of the mock and are labeled as such.
- Record harness runtime and report generation time; no performance target.

---

## 11. STOP conditions

Stop and report if:

- A real model, GPU, or network is required.
- The strategy semantics cannot be defined honestly without a Manager decision.
- A new dependency is needed.
- The bind mount cannot run.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- A `.env` file would need to be read, moved, or changed.
- A real PII value or secret is encountered.

---

## 12. Report format

Write `reports/implementation/T-015.md`:

```markdown
# Implementation Report - T-015

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Harness inventory
| Strategy | Status | Metrics | Notes |

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Harness Pytest (mounted) - pass/fail, counts
- CLI runs - pass/fail
- Ruff/mypy (evals) - pass/fail
- Existing AI suite - pass/fail, counts
- Structure verifier - pass/fail or unchanged owner blocker

## Evaluation gate
Harness infrastructure only. Mock results are not model quality.

## Privacy and security review
No payloads, synthetic data, no network, no secrets.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-016 and T-017 are separate tasks and are not authorized by this prompt.
