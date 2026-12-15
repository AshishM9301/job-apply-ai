# T-013C — End-to-end AI evaluation suite

**Status:** `READY`
**Type:** AI evaluation infrastructure
**Dependencies:** T-013B (`VERIFIED`)
**Decisions:** D-038 (AI E2E ≠ browser E2E), D-030 (EDD), D-031 (dataset splits), D-035 (real-model gate)
**Evaluation gate:** This task builds the E2E layer and is verified by its own deterministic meta-tests.
No model is called; no accuracy claim is made.

---

## 1. Read before editing

1. `AGENTS.md` §3.4, §3.5, §3.8, §6, §7.
2. `SPEC.md` NFR-EVAL-002, NFR-EVAL-007, NFR-EVAL-008, NFR-EVAL-013; FR-INGEST-004.
3. `EVALS.md` §2.1 (AI E2E vs browser E2E), §4.5 (workflow/E2E coverage), §5.1–§5.3 (metrics,
   uncertainty, metadata), §6.5–§6.6 (repetitions, native Ollama), §11 (execution commands), §12
   (reporting standards).
4. `ARCHITECTURE.md` §12 (evaluation architecture), §9 (structured outputs).
5. `PRIVACY.md` §6.5 (evaluation artifacts).
6. `DECISIONS.md` D-030, D-031, D-035, D-038.
7. `NOTES.md` T-013C, T-030, T-036, T-039.
8. `services/ai/evals/suites/workflow/**` (the pattern to mirror), `services/ai/evals/runners/fast.py`,
   `services/ai/evals/harness/**`, `services/ai/evals/evaluators/**`,
   `services/ai/evals/fixtures/**`, `services/ai/evals/tests/**`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Build the end-to-end **AI** evaluation layer that later tool tasks register into:

- a raw-input scenario schema (resume text, JD text, questions, saved answers) with synthetic-sentinel
  enforcement and no preprocessed fields;
- a tool-adapter protocol plus a registry, so T-030–T-037 add real adapters without changing the runner;
- a deterministic fake adapter that proves the harness without claiming model quality;
- deterministic scoring for final-output task success, evidence coverage, unsupported claims,
  length/format constraints, and token/cost/latency capture;
- a JSON report with dataset/prompt/model identity, `n`, uncertainty, and explicit `NOT RUN` labels for
  real-model runs;
- a CLI with exit codes, mirroring the workflow suite.

Browser (Playwright) evidence is out of scope and must never be produced or implied here.

---

## 3. Requirements

### 3.1 Raw-input scenario schema (`suites/e2e/schema.py`)

- Pydantic model, `extra="forbid"`, with: `id`, `datasetId`, `datasetVersion`, `split`
  (`dev|heldout|adversarial|regression`), `tool` (registered enum), `input`
  (`resume_text`/`jd_text`/`questions`/`answers`, all optional but at least one required),
  `expected` (task-success fields, required evidence descriptors, max length, forbidden substrings),
  `limits` (deadline, max output tokens), `metadata` (`synthetic: true` enforced, license, createdAt).
- Reject any field that looks preprocessed (`extracted`, `profile`, `requirements`, `analysis`,
  `chunks`, `embedding`) with a clear error: the scenario must start from raw user input.
- Every text input must contain the `SYNTHETIC_` marker; reject otherwise.
- IDs unique per file; tool must exist in the adapter registry.

### 3.2 Adapter protocol and registry (`suites/e2e/runner.py`)

```python
class ToolAdapter(Protocol):
    tool: str
    async def run(self, scenario: RawScenario) -> ToolRun: ...
```

- `ToolRun`: `output` (JSON-serializable final output), `evidence` (`list[EvidenceRef]`), `usage`
  (`input_tokens`, `output_tokens`, `reasoning_tokens|None`, `model_calls`, `retries`),
  `latency_ms`, `model` (name/version/digest/quantization or `None` for mock), `mode`
  (`mock|real`), `failures` (`list[str]` code strings only).
- Registry: `register(adapter)`, `get(tool)`, `registered()`. Unknown tool → typed error.
- The runner executes each scenario with a per-scenario deadline, converts adapter exceptions into a
  failed scenario (code only, no payload), and never lets one scenario abort the file.

### 3.3 Deterministic fake adapter (`suites/e2e/fake_tool.py`)

- Mirrors the T-013B approach: a scripted, deterministic adapter that reads the raw input and returns a
  fixed synthetic output derived from the scenario's `expected` fields, with fixed usage and latency.
- It must be clearly non-evidence: `mode="mock"`, `model=None`, and the report marks the run
  `evidenceClass="harness"` (not model quality).
- A failing-adapter test double (raising, timing out, malformed output) supports failure-path tests.

### 3.4 Scoring (`suites/e2e/scoring.py`)

Deterministic scorers with hand-checkable fixtures:

- `task_success`: required fields present and equal to expected values (normalized where documented).
- `evidence_coverage`: expected evidence descriptors matched by source type and locator; missing →
  unsupported.
- `unsupported_claims`: claims without evidence (reuse the existing claim/evaluator logic if it fits;
  do not duplicate metric definitions).
- `length_ok`, `forbidden_absent`.
- Aggregate per scenario and overall; proportions report `n` and a Wilson interval using the existing
  helper; zero-denominator cases return `None` with a reason (existing metric contract).
- Cost: compute only from a documented local host-rate assumption or `0` with the assumption stated;
  never invent a cloud price.

### 3.5 Report (`suites/e2e/report.py` or inside `run.py`)

Required blocks:

```json
{
  "suite": "e2e",
  "mode": "mock",
  "dataset": {"datasetId": "...", "version": "...", "split": "...", "sha256": "..."},
  "promptRegistry": {"entries": [{"id": "...", "version": "...", "sha256": "..."}]},
  "model": null,
  "engine": {"name": null, "version": null},
  "hardware": {"source": "not_collected", "reason": "mock run"},
  "cases": [{"scenarioId": "...", "status": "passed|failed", "scores": {...}, "usage": {...}, "latencyMs": 0, "failures": []}],
  "totals": {"cases": 0, "passed": 0, "failed": 0},
  "notRun": ["real_model_e2e"],
  "evidenceClass": "harness",
  "generatedAt": "..."
}
```

- Mock runs must set `model: null`, `evidenceClass: "harness"`, and `notRun: ["real_model_e2e"]`.
- Real-model runs (not executed here) must populate model/engine/hardware/inference settings and must be
  labelled `mode: "real"`; the schema must require those fields when `mode == "real"`.
- No payload text in the report: IDs, counts, scores, codes only.

### 3.6 CLI (`suites/e2e/run.py`)

```powershell
python -m suites.e2e.run --scenarios fixtures/e2e --json
```

- Exit 0 when every scenario matches expectations, 1 when a scenario fails, 2 on invalid arguments.
- `--require-real-model` makes the run exit 1 with `NOT RUN` when no real adapter is available (never
  silently substitutes the mock).
- Deterministic output ordering.

---

## 4. Allowed files

```text
services/ai/evals/suites/e2e/**
services/ai/evals/runners/**            (only if a shared helper must move; prefer none)
services/ai/evals/fixtures/**
services/ai/evals/tests/**
reports/implementation/T-013C.md
```

Nothing else. Do not modify datasets, evaluator metric definitions, harness report/metadata modules,
planner documents, app code, or prompts.

---

## 5. Numbered steps

1. `git status --short` (tree is clean at HEAD `39bfaf2`).
2. Implement the scenario schema with raw-input and sentinel enforcement.
3. Implement the adapter protocol, registry, deadline/failure handling, and runner.
4. Implement the deterministic fake adapter and the failing test doublers.
5. Implement the scorers with hand-computed fixtures.
6. Implement the report builder and CLI with the documented exit codes.
7. Add synthetic raw-input fixtures under `fixtures/e2e/`.
8. Write the tests (§6).
9. Run §6 and capture exact output.
10. Confirm only allowed files changed.
11. Write `reports/implementation/T-013C.md`.
12. Stop. Do not start T-030 or T-036.

---

## 6. Required tests and commands

Deterministic and offline; no model, network, or `.env`.

- Raw-input integrity: a scenario with a preprocessed field is rejected; a non-`SYNTHETIC_` input is
  rejected; `extra` fields rejected; duplicate IDs rejected; unknown tool rejected.
- Adapter registry: register/get/list; duplicate registration is a typed error.
- Runner: success path; adapter raising → failed case with a code only; timeout → failed; malformed
  output → failed; one failure does not abort the remaining scenarios.
- Scoring: hand-computed success, coverage, unsupported claims, length, forbidden substring; Wilson
  interval and `None` for empty denominators.
- Report: required keys; mock run has `model: null`, `evidenceClass: harness`, `notRun`; a
  `mode="real"` report without model metadata is rejected by the schema.
- CLI: exit 0 on the corpus, exit 1 on a failing scenario, exit 2 on bad arguments,
  `--require-real-model` → exit 1 with `NOT RUN`.
- Isolation: no Playwright import; no payload text in the report; no network call (socket guard or
  equivalent).
- Regression: full mounted suite grows from 353 passed + 1 skipped.

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/pytest evals/tests -q -p no:cacheprovider"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/pytest -q -p no:cacheprovider"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache src evals; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache evals"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m datasets.validate
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m suites.e2e.run --scenarios fixtures/e2e --json
pnpm run verify:structure
```

Baseline: evals suite currently 115 tests; it must grow. Dataset validator must stay `VALIDATION OK`.

---

## 7. Acceptance criteria

1. The runner consumes raw inputs only; preprocessed or non-synthetic inputs are rejected.
2. Adapters register by tool; unknown/duplicate registration is a typed error.
3. The fake adapter proves the harness deterministically and is labelled non-evidence (`harness`, mock).
4. Scoring is deterministic and hand-checkable, with Wilson intervals and explicit undefined cases.
5. The report carries dataset/prompt identity, `n`, scores, usage, latency, `notRun`, and
   `evidenceClass`; mock runs never claim model quality.
6. A real-model report missing model/engine/hardware is rejected.
7. CLI exit codes match §3.6 and `--require-real-model` never substitutes the mock.
8. Failures are contained to the failing scenario with code-only reasons; no payloads are logged or
   reported.
9. Browser E2E is neither imported nor claimed.
10. All commands in §6 pass; dataset validator remains `VALIDATION OK`.
11. Only allowed files changed; no Git write.
12. `reports/implementation/T-013C.md` is complete and honest, with real-model runs `NOT RUN`.

---

## 8. Privacy and security requirements

- Synthetic fixtures only; `SYNTHETIC_` enforced; no real resumes, JDs, or personal data.
- No payload text in reports, logs, or failure codes; IDs/counts/scores only.
- No network, model, or tool execution; the fake adapter is in-process.
- No external evaluator SaaS, telemetry, or analytics.
- Datasets are read-only; no tuning against held-out or adversarial splits.
- Threat mapping: TM-015 (untrusted data), TM-023 (cross-job), NFR-PRIV-008, NFR-EVAL-013.

---

## 9. Performance and evaluation

- This task measures nothing about model quality. It must record latency/token fields correctly when a
  real adapter lands, but the mock run reports harness placeholders only.
- No throughput or cost claim; cost is an assumption-based calculation or `0` with the assumption
  documented.
- Report exact suite runtime; no target.

---

## 10. Environment constraints

- Windows host; PowerShell 5.1-compatible commands.
- Python only in the AI container; `PYTHONPATH` must include `src` and `evals` where the suite needs both.
- No dependency installs, image pulls, model downloads, or Compose starts.
- PowerShell 7 and pinned Node 22 remain unverified environment debt.

---

## 11. STOP conditions

Stop and report if: a dependency is needed; a real model would be required; dataset files would need
editing; a contract/metric definition would need changing; browser tooling seems necessary; a change
outside the allowed paths is required; or the task cannot be completed honestly in one session.

---

## 12. Report format

```markdown
# Implementation Report — T-013C

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Scenario and adapter contract
Schema, raw-input enforcement, registry, deadline/failure handling.

## Scoring
Definitions, fixtures, uncertainty handling.

## Report schema
Required keys, mock vs real labelling, NOT RUN.

## Files created or modified

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Suite tests — pass/fail, counts
- CLI — exit codes observed
- Regression — counts
- Not run — reason

## Evaluation gate
- Component: scoring tests
- Workflow: runner failure paths
- AI end-to-end: harness only; real-model `NOT RUN`
- Performance: none claimed

## Privacy and security review

## Deviations

## Limitations, risks, and follow-ups
T-030+ adapter registration, T-017 real-model execution, T-013F gate, PS7/Node22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-030 and all other tasks are not authorized by this prompt.
