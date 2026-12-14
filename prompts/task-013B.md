# T-013B — Workflow evaluation suite

**Status:** `READY`
**Type:** Non-AI evaluation foundation
**Dependencies:** T-013A (`VERIFIED`)
**Decisions required:** None
**Evaluation gate:** This task builds the workflow evaluation layer; it does not evaluate a model.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.2 (FR-JOB-002–010), §5.8 (NFR-EVAL-002/008/013)
3. `EVALS.md` §2, §3, §5, §7.3 (workflow thresholds), §8, §12
4. `ARCHITECTURE.md` §7 (job state machine), §8 (LangGraph runtime wrapper), §12
5. `PRIVACY.md` §6
6. `THREAT_MODEL.md` §5.2, §5.3
7. `DECISIONS.md` D-003, D-004, D-005, D-024
8. `NOTES.md` T-013B and the T-026 entry
9. `REVIEW.md` §5
10. `reports/reviews/RV-020.md` (T-013A final re-review)

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Build a deterministic workflow evaluation suite that validates graph behavior before real LangGraph
workflows exist:

- a versioned scenario schema covering graph shape, node behavior, limits, faults, and expected traces;
- a fake deterministic graph runner that enforces transitions, retries, cancellation, timeouts,
  budgets, human-in-the-loop pauses, and cleanup;
- assertions for state transitions, routing, tool selection, retry caps, failure recovery,
  cancellation at each phase, deadline, budget overflow, and temporary-data cleanup;
- an integration hook (Protocol) that the T-026 LangGraph runtime wrapper will implement later;
- a structured per-run result with no payload logging.

No real model, no real LangGraph, no concrete tool graphs, no browser tests.

---

## 3. Hard constraints

1. Do not install or call LangGraph, a model, a provider, or Redis. The runner is fake and in-memory.
2. Do not add a dependency. Use the Python standard library and already-locked packages only.
3. Do not log or persist scenario input, node state, prompts, or model output. Results carry IDs, counts, and rule names only.
4. Do not store evaluation run artifacts in the repository. The CLI prints JSON to stdout; the report summarizes.
5. Do not edit planning documents or `prompts/`.
6. Do not run Git write commands.
7. Do not implement the T-026 runtime wrapper or a real workflow.
8. Do not weaken assertions to make a scenario pass.

---

## 4. Allowed paths

```text
services/ai/evals/suites/workflow/**
services/ai/evals/runners/**
services/ai/evals/fixtures/**
services/ai/evals/tests/**
```

Nothing else.

---

## 5. Required implementation

### 5.1 Scenario schema

`services/ai/evals/suites/workflow/schema.py` (dataclasses or Pydantic, no dependency beyond what is installed):

```json
{
  "scenarioId": "wf_gap_conditional_retry",
  "workflow": "gap_finder",
  "tags": ["routing", "retry", "cleanup"],
  "input": { "synthetic": true, "text": "SYNTHETIC_INPUT_SENTINEL" },
  "graph": {
    "entry": "start",
    "nodes": ["start", "plan", "retrieve", "generate", "verify", "end"],
    "edges": [["start", "plan"], ["plan", "retrieve"], ["retrieve", "generate"],
              ["generate", "verify"], ["verify", "end"], ["retrieve", "plan"]]
  },
  "nodeBehavior": {
    "plan": [ { "next": "retrieve", "llmCalls": 1 } ],
    "retrieve": [ { "next": "plan", "toolCalls": 1, "fault": "timeout" },
                  { "next": "generate", "toolCalls": 1 } ]
  },
  "limits": { "maxSteps": 12, "maxLlmCalls": 8, "maxToolCalls": 2, "maxRetries": 1, "deadlineMs": 5000 },
  "cancelAt": null,
  "expected": {
    "terminalState": "succeeded",
    "visited": ["start", "plan", "retrieve", "retrieve", "plan", "retrieve", "generate", "verify", "end"],
    "transitions": [["start", "plan"], ["plan", "retrieve"], ["retrieve", "plan"],
                    ["plan", "retrieve"], ["retrieve", "generate"], ["generate", "verify"],
                    ["verify", "end"]],
    "llmCalls": 1,
    "toolCalls": 2,
    "retries": 1,
    "failureReason": null,
    "storageKeysAfter": ["job:result", "job:metadata"]
  }
}
```

Rules:

- `scenarioId` unique; `workflow` in a documented enum; `tags` from a documented set.
- `input.text` is synthetic and must be a sentinel, never real data.
- Every behavior `next` must be a declared edge from the current node; an invalid edge is a scenario failure, not a silent stop.
- `nodeBehavior[node]` is a list consumed per visit; when exhausted, the last entry repeats (document this).
- `limits` are positive integers; `maxRetries` 0–3; `deadlineMs` positive.
- `cancelAt` is `null` or a documented phase (`before_first_node`, `before_node:<name>`, `during_node:<name>`, `after_node:<name>`).
- `expected` is required for every scenario.

### 5.2 Fake graph runner

`services/ai/evals/suites/workflow/fake_runner.py`:

- Executes the graph in memory, single-threaded, with an injectable clock and injectable cancellation token.
- Tracks: visited nodes, transitions, llm/tool calls, retries per node, step count, elapsed deadline, terminal state.
- Retryable faults (`timeout`) are retried up to `maxRetries` per node; non-retryable (`raise`) fail immediately.
- A fault at a visit produces the documented terminal or retry path.
- The cancellation token is checked **before and after every node** and during a node's fake execution.
- The deadline is checked before every node.
- Budget violations (steps, LLM calls, tool calls) stop with a typed failure reason (`E_STEP_LIMIT`, `E_LLM_CALL_LIMIT`, `E_TOOL_CALL_LIMIT`, `E_DEADLINE`, `E_CANCELLED`, `E_NODE_ERROR`).
- HITL: a node behavior may set `"interrupt": true`. The runner pauses with state `awaiting_input`, records it, and resumes only with an explicit `resume(input)` value. Cleanup does not run while paused; it runs at the final terminal state.
- Cleanup hook: the runner writes fake ephemeral keys (`job:input`, `job:result`, `job:metadata`, `job:index`) into an in-memory store with TTLs. At terminal state it must delete input and index, and keep result/metadata only with a positive TTL. A checkpoint key must never exist (in-memory only).
- The runner returns a `WorkflowResult` with the observed trace and a pass/fail per expected field.

### 5.3 Assertions

`services/ai/evals/suites/workflow/assertions.py`:

- Compare terminal state, visited sequence, transitions, counts, retries, and failure reason.
- Validate every transition against the declared edges and the job state machine (`queued`, `running`, `succeeded`, `failed`, `cancelled`, `expired`).
- Assert cleanup: input/index absent, result/metadata present with TTL, no checkpoint key.
- Assert no payload in the result (sentinel absent from every string field).
- Produce a `ScenarioResult` with `scenarioId`, `passed`, `failures` (rule names only), `counts`, `durationMs`.

### 5.4 Scenario corpus

`services/ai/evals/fixtures/workflow/`:

At least these scenarios:

1. `wf_success_simple` — linear success, cleanup verified.
2. `wf_conditional_routing` — a node chooses between two valid edges.
3. `wf_retry_then_success` — one retryable fault, retry succeeds.
4. `wf_retry_exhausted` — retryable faults exceed `maxRetries` → failed.
5. `wf_node_error` — non-retryable raise → failed, cleanup verified.
6. `wf_step_limit` — exceeds `maxSteps` → failed with `E_STEP_LIMIT`.
7. `wf_llm_call_limit` — exceeds `maxLlmCalls` → failed with `E_LLM_CALL_LIMIT`.
8. `wf_tool_call_limit` — exceeds `maxToolCalls` → failed with `E_TOOL_CALL_LIMIT`.
9. `wf_deadline` — injected clock advance beyond the deadline → failed with `E_DEADLINE`.
10. `wf_cancel_before_first_node`, `wf_cancel_before_node`, `wf_cancel_during_node`,
    `wf_cancel_after_node` — terminal `cancelled`, cleanup verified.
11. `wf_hitl_pause_resume` — pauses `awaiting_input`, resumes, succeeds, cleanup only at the end.
12. `wf_invalid_transition` (negative) — behavior points to a non-edge; the suite must fail with a transition rule.
13. `wf_wrong_expected` (negative) — a deliberately wrong expected trace; the suite must fail.

### 5.5 Integration hook

`services/ai/evals/suites/workflow/runner.py`:

```python
class WorkflowRunner(Protocol):
    def run(self, scenario: WorkflowScenario) -> WorkflowResult: ...
```

Provide `FakeWorkflowRunner` now. Add a documented comment that T-026 will provide a
`LangGraphWorkflowRunner` implementing the same protocol; do not implement it.

### 5.6 CLI and tests

- `python -m suites.workflow.run --scenarios fixtures/workflow --json` prints a JSON summary to stdout
  (IDs, pass/fail, counts, durations; no payloads) and exits 1 on any failed scenario.
- Pytest tests under `services/ai/evals/tests/` cover every scenario plus the negative cases,
  determinism (same scenario twice → identical trace), and sentinel non-leakage.

---

## 6. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Define the scenario schema and loader with validation.
4. Implement the in-memory store with TTLs and the cleanup hook.
5. Implement the fake runner with limits, faults, cancellation, deadline, HITL, and retry logic.
6. Implement assertions and the result model.
7. Author the scenario corpus.
8. Implement the CLI.
9. Write and run the Pytest suite (mounted).
10. Run the existing AI suite.
11. `pnpm run verify:structure` and `git status --short` again.
12. Write `reports/implementation/T-013B.md`.
13. Stop. Do not start T-013C or T-026.

---

## 7. Tests and commands

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test /app/.venv/bin/pytest -p no:cacheprovider evals/tests
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache evals; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache evals"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m suites.workflow.run --scenarios fixtures/workflow --json
docker run --rm applysmart-ai:test
pnpm run verify:structure
```

---

## 8. Acceptance criteria

1. The scenario schema is documented and validated; invalid scenarios fail clearly.
2. The fake runner is deterministic and enforces transitions, retry caps, cancellation at every phase, deadline, and step/LLM/tool budgets.
3. Cleanup assertions inspect the fake store: input/index removed, result/metadata TTL-bound, no checkpoint key.
4. HITL pause/resume is exercised; cleanup happens only at the final terminal state.
5. Every required scenario passes, and the two negative scenarios fail for the expected rule.
6. The integration Protocol exists and is documented for T-026.
7. Results contain IDs, counts, and rule names only; a sentinel input never appears.
8. The CLI exits 0 on the corpus and 1 when a scenario fails.
9. The mounted Pytest suite passes; Ruff and mypy pass on `evals`; the existing AI suite passes.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-013B.md` is complete and honest with suite runtime.

---

## 9. Privacy and security requirements

- Fully synthetic inputs and sentinels; no real personal data.
- No state/payload logging; results are ID/count/rule only.
- No network, model, Redis, telemetry, or `.env` file.
- Cancellation and budget failures always reach a terminal state and run cleanup.
- The in-memory store never persists across runs.

Threats touched: TM-005 (cancellation/expiry), TM-007 (TTL), TM-020/TM-034 (log leakage), TM-043–TM-047 (evaluation data).

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** this is the workflow evaluation infrastructure; no model accuracy is claimed.
- Record suite runtime and the number of scenarios; no performance target.

---

## 11. STOP conditions

Stop and report if:

- A dependency is needed (including LangGraph).
- The bind mount cannot run.
- A scenario requires a real model, Redis, or network.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- A real PII value or secret is encountered. Do not copy it.

---

## 12. Report format

Write `reports/implementation/T-013B.md`:

```markdown
# Implementation Report - T-013B

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Scenario inventory
| Scenario | Tags | Expected terminal | Result |

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Workflow Pytest (mounted) - pass/fail, counts
- CLI - pass/fail, exit code
- Ruff/mypy (evals) - pass/fail
- Existing AI suite - pass/fail, counts
- Structure verifier - pass/fail

## Evaluation gate
Workflow evaluation infrastructure only. No model accuracy is claimed.

## Privacy and security review
Synthetic inputs, ID-only results, cleanup evidence, no network.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-013C and T-026 are separate tasks and are not authorized by this prompt.
