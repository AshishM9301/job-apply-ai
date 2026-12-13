# REVIEW.md — Independent Review Protocol and Initial State

**Status:** DRAFT — no implementation has been reviewed
**Version:** 0.1.0
**Date:** 2026-12-13
**Owner:** Manager
**Related:** `AGENTS.md`, `NOTES.md`, `SPEC.md`, `EVALS.md`, `PRIVACY.md`, `THREAT_MODEL.md`

---

## 1. Purpose

This document defines how ApplySmart work is reviewed, what evidence is required, and the current
review state. It exists to prevent three failure modes:

1. A Coder approving its own work.
2. A task being marked complete because tests were written to match the implementation.
3. Privacy, security, or performance claims being accepted without evidence.

Review is a gate, not a formality. A PASS is a claim that the reviewer independently verified the
acceptance criteria and found no open blocking issue.

---

## 2. Independence rules

1. The session that wrote or modified an artifact cannot be the sole reviewer.
2. The Manager may review planning documents but cannot independently verify their own
   implementation claims.
3. The Tester/Reviewer must start from the task, requirements, and acceptance criteria—not from the
   Coder's summary.
4. The Tester must run the tests themselves. Reading a Coder's test output is not enough.
5. The Tester must inspect the diff/files and look for out-of-scope changes, secrets, disabled tests,
   and hidden network calls.
6. The Tester does not silently modify production code. Proposed changes belong in the review report
   and, if authorized, a new fix task.
7. The Manager records the final status only after reading the review report and checking the
   evidence.

---

## 3. Review types

| Type | When | Reviewer | Output |
|---|---|---|---|
| Task review | Every task after `IMPLEMENTED` | Tester | `reports/reviews/T-xxx-review.md` |
| Security review | Auth, crypto, sessions, tools, deployment, integrations | Tester + security-minded reviewer | Security findings in the task review |
| Privacy review | Retention, logging, storage, vault, telemetry, OAuth | Tester + privacy reviewer | Privacy checklist in the task review |
| Planning review | Before implementation starts and before each phase gate | Owner/independent reviewer | Approval or change requests |
| Release review | Before public release | Independent reviewer + Manager | Go/no-go verdict |
| Incident review | After a security/privacy incident | Manager + Tester | Root cause, fix task, regression test |

---

## 4. Required evidence for every task review

The review report must include:

1. **Task and requirement mapping** — each acceptance criterion and requirement ID, with evidence.
2. **Files inspected** — exact paths; confirm scope.
3. **Commands run** — exact commands and results, including failures and skipped tests.
4. **Test quality review** — are tests meaningful, deterministic, and not written to pass trivially?
5. **Negative-path review** — invalid, expired, foreign, oversized, cancelled, failed, cleanup.
6. **Privacy review** — what data is handled, stored, logged, and deleted.
7. **Security review** — auth, ownership, injection, secrets, network, dependencies.
8. **Performance claims** — measured or unmeasured; no target presented as achieved.
9. **Scope review** — no out-of-scope files/features.
10. **Residual risks and follow-ups**.

For AI-related tasks, the reviewer must additionally record:

12. **Evaluation layers executed** — component, workflow, end-to-end AI, regression,
    adversarial/security, performance/cost, and ablation where applicable. State which ran and which
    did not.
13. **Dataset identity** — dataset ID, version, split, SHA-256, and whether the split is development,
    held-out, adversarial, or regression.
14. **Baseline comparison** — baseline ID, model/engine/quantization/prompt/schema/hardware, metric
    deltas, confidence intervals, and whether the change is within tolerance.
15. **Real-model evidence** — exact command, model, engine, quantization, hardware, date, and sample
    size. `NOT RUN` is recorded as `NOT RUN`, never inferred as a pass.
16. **Metric correctness** — the reviewer re-computes at least one metric from raw results or checks a
    hand-computed fixture; an evaluator bug invalidates the report.
17. **Leakage and overfitting check** — held-out data was not used for tuning; no near-duplicate
    leakage across splits; no test-set-specific branching in production code.
18. **Threshold and expected-result integrity** — no dataset, expected output, or threshold was
    weakened in the change under review.
19. **Verdict** — PASS, FAIL, or BLOCKED, with severity-ranked findings.

Evidence must be reproducible. Screenshots alone are not sufficient for security or privacy claims.
"Tests pass" without the command and output is not evidence.

---

## 5. Review checklist

### 5.1 Architecture and scope

- [ ] The implementation matches `ARCHITECTURE.md` boundaries.
- [ ] No cross-boundary import (web↔AI, server↔vault, service internal modules).
- [ ] Only allowed paths changed.
- [ ] No new dependency/service/database/network call without approval.
- [ ] Contracts generated, versioned, and validated on both sides.
- [ ] No silent architectural decision.

### 5.2 Functional correctness

- [ ] Acceptance criteria met with evidence.
- [ ] Input validation at the boundary.
- [ ] Output schema validation.
- [ ] Error taxonomy and user-safe messages.
- [ ] Cancellation, expiry, retry, and idempotency paths.
- [ ] No fabricated claims; evidence and claim ledger present.
- [ ] Deterministic logic used where required.

### 5.3 Privacy

- [ ] No persistent server-side career data.
- [ ] Raw input deleted at terminal state.
- [ ] TTLs set on every ephemeral key.
- [ ] Session deletion purges or reports partial.
- [ ] No payload/token/cookie/PII logs.
- [ ] No external telemetry/analytics/APM.
- [ ] Redaction applied where required.
- [ ] Vault keys/passphrase never transmitted.
- [ ] No zero-knowledge claim.
- [ ] Retention documented.

### 5.4 Security

- [ ] Session cookie attributes and ownership checks.
- [ ] CSRF/origin protection.
- [ ] Internal service HMAC/timestamp/nonce.
- [ ] Redis auth/no persistence/private network.
- [ ] Prompt injection treated as data; no tool escalation.
- [ ] No arbitrary network/shell/filesystem/browser tools.
- [ ] XSS-safe rendering and CSP.
- [ ] Secrets not committed, logged, or baked into images.
- [ ] Dependencies/images pinned and scanned.
- [ ] Error responses sanitized.
- [ ] Debug endpoints absent.

### 5.5 Testing

- [ ] Required tests exist and pass.
- [ ] Negative and adversarial cases covered.
- [ ] Tests are deterministic and network-free in CI.
- [ ] No skipped/todo/expected-fail tests hiding gaps.
- [ ] Test fixtures use synthetic data only.
- [ ] Cleanup tests inspect actual storage, not just status codes.

### 5.6 Evaluation (AI tasks)

- [ ] The task's evaluation gate is defined in `EVALS.md` and `NOTES.md`.
- [ ] Component, workflow, and end-to-end AI evaluations exist and ran.
- [ ] Regression comparison is against an approved baseline with matching metadata.
- [ ] Adversarial/security suite ran; zero unauthorized behavior or leakage.
- [ ] Real-model evidence exists; no mock substitution.
- [ ] Dataset version/split/hash recorded; held-out not tuned.
- [ ] Evaluators are deterministic and unit-tested; at least one metric spot-checked.
- [ ] Sample sizes and uncertainty reported; no point estimate presented as a guarantee.
- [ ] Token, latency, memory, and cost measured or explicitly `NOT RUN`.
- [ ] Thresholds and expected results were not weakened.
- [ ] Browser E2E is not presented as AI quality evidence.
- [ ] A–E ablation justifies any added architectural complexity.

### 5.7 Performance and cost

- [ ] No unmeasured accuracy/latency/cost claim.
- [ ] Token/call/time budgets enforced.
- [ ] p50/p95 and environment recorded if performance is claimed.
- [ ] Failure/retry costs considered.

### 5.8 Documentation and reporting

- [ ] Implementation report honest and complete.
- [ ] Deviations explained.
- [ ] Contracts/docs updated.
- [ ] Follow-ups identified.
- [ ] No secrets or real data in the report.

---

## 6. Verdicts and severities

### Verdicts

| Verdict | Meaning |
|---|---|
| **PASS** | All acceptance criteria independently verified, mandatory evaluations passed on held-out data with real-model evidence, and no open P0/P1/P2 findings. |
| **FAIL** | One or more acceptance criteria not met, a mandatory evaluation failed, a required real-model run was replaced by a mock, or a blocking defect/security/privacy issue exists. |
| **BLOCKED** | Review cannot be completed because evidence, environment, a real-model run, or a decision is missing. A missing mandatory evaluation is `BLOCKED`, not `PASS`. |

There is no "conditional pass." If follow-ups are required, the verdict is FAIL or BLOCKED with a
fix task. Minor P3 findings may be listed with PASS only if they are explicitly accepted as
follow-ups by the Manager and do not affect the task's acceptance criteria.

### Severity

| Severity | Meaning | Release effect |
|---|---|---|
| **P0** | Active data exposure, auth bypass, secret leak, destructive data loss | Stop; fix immediately |
| **P1** | Exploitable vulnerability, privacy guarantee broken, cross-session access, fabricated claims shipped | Block merge/release |
| **P2** | Significant correctness/security weakness with a workaround | Fix before release |
| **P3** | Minor quality, documentation, or hardening issue | Follow-up allowed |

---

## 7. Review report template

```markdown
# Review — T-xxx

## Verdict
PASS | FAIL | BLOCKED

## Independence
Reviewer session, date, and confirmation that the reviewer did not write the implementation.

## Scope
Task ID, allowed paths, files inspected, and any out-of-scope changes observed.

## Requirement and acceptance mapping
| Requirement/AC | Evidence | Result |
|---|---|---|

## Commands and results
- command — result

## Test quality
Are the tests meaningful? Any skipped/weak tests? Any test-only code paths?

## Evaluation evidence (AI tasks)
| Layer | Command | Dataset/version/hash | Model/engine | n | Result | Uncertainty |
|---|---|---|---|---|---|---|

- Real-model evidence: executed / `NOT RUN` (reason)
- Baseline comparison: within tolerance? yes/no
- Metric spot-check: recomputed value and method
- Leakage check: pass/fail with evidence
- Threshold or expected-result changes: none / decision ID and approval

## Privacy review
Data handled, storage, logs, retention, deletion, vault, telemetry.

## Security review
Auth, ownership, CSRF, injection, secrets, network, dependencies, XSS.

## Performance claims
Measured/unmeasured; evidence.

## Findings
| ID | Severity | Finding | Evidence | Required action |
|---|---|---|---|---|

## Residual risks
...

## Follow-ups
...

## Recommendation
PASS/FAIL/BLOCKED with rationale. Do not mark VERIFIED.
```

---

## 8. Initial review state

### 8.1 Repository baseline — REVIEW-000

| Field | Value |
|---|---|
| Date | 2026-12-13 |
| Reviewer | Manager |
| Scope | Repository inspection at planning start |
| Findings | At planning start: only `README.md` present; Git not initialized; no code/dependencies/CI/infrastructure. |
| External repos | `job-apply-t3` HTTP 404; `pdf-service` and `gap-finder` public but no detected license; not audited. |
| Verdict | N/A — no implementation to review |
| Follow-up | D-023 (Git), OQ-008 (license/reuse) |

This is an observation, not an independent implementation review.

**Current repository state (2026-12-13, update):** a local Git repository now exists with no commits
and no remote. All planning documents are untracked. This changes the review-evidence risk, not the
observation above.

### 8.2 Planning package — REVIEW-001

| Field | Value |
|---|---|
| Date | 2026-12-13 |
| Author | Manager |
| Scope | `AGENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `NOTES.md`, `REVIEW.md`, `prompts/task-001.md` |
| Status | **DRAFT — PENDING OWNER APPROVAL** |
| Independent review | Not yet performed |
| Known gaps | High-impact decisions unresolved; no target hardware; no legal review; Git absent; external repos not audited; no measured performance. |
| Verdict | Not applicable until owner/independent review |

The planning package is internally consistent but is not an approved implementation authorization.
The manager cannot approve its own high-impact decisions.

### 8.3 Evaluation-Driven Development integration — REVIEW-002

| Field | Value |
|---|---|
| Date | 2026-12-13 |
| Author | Manager |
| Scope | `README.md`, `AGENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, `EVALS.md`, `DECISIONS.md`, `NOTES.md`, `REVIEW.md`, `prompts/` |
| Status | **DRAFT — PENDING OWNER APPROVAL** |
| Change | Added seven mandatory evaluation layers, dataset governance, ablation A–E, real-model gate, threshold registry, and evaluation tasks T-013A–T-013F |
| Independent review | Not yet performed |
| Known gaps | Thresholds are proposals; judge model, annotation capacity, and evaluation hardware unconfirmed; no baseline exists. |
| Verdict | Not applicable until owner/independent review |

This integration does not record any measured result. Every threshold and performance figure remains a
proposal until a reproducible baseline exists and the owner approves the gate.

### 8.4 Task review log

| Task | Status | Reviewer | Verdict | Date | Report |
|---|---|---|---|---|---|
| T-001 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-001.md` |
| T-002 | BLOCKED | Independent QA | FAIL (re-review RV-005: AC-6) | 2026-12-13 | `reports/reviews/RV-005.md` (prior: `RV-002.md`) |
| T-002A | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-003.md` |
| T-003 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-004.md` |
| T-004–T-012 | TODO/BLOCKED | — | — | — | — |
| T-013–T-019, T-013A–T-013F | TODO/BLOCKED | — | — | — | — |
| T-020–T-057 | TODO/BLOCKED | — | — | — | — |

**T-001 review note (RV-001, 2026-12-13):** PASS with 5 non-blocking suggestions
(0 blockers, 0 should-fix). The Manager independently confirmed the acceptance criteria and re-ran the
final gate on 2026-12-13: the structure verifier passed twice (exit 0), the empty-root negative test
failed correctly (exit 1), and no `.env`, key, generated directory, lockfile, Dockerfile, Compose file,
or CI workflow exists. T-001 is recorded as `VERIFIED` in `NOTES.md`. The SUG-001–SUG-005 suggestions
are accepted as non-blocking follow-ups. PowerShell 7 execution remains NOT VERIFIED because `pwsh`
is not installed; this is recorded as review debt, not waived. Full findings:
`reports/reviews/RV-001.md`.

**T-002 review note (RV-002, 2026-12-13):** FAIL solely on AC-12: the T-001 verifier rejects the
`node_modules`/`.next` directories that T-002 requires, so `pnpm run verify:structure` cannot pass
post-install (exit 1, 516 generated-directory findings; reproduced by the Manager); a clean copy
passes. All other acceptance criteria pass independently (lint, typecheck, 6 Vitest tests, build, 5
Playwright tests, Docker non-root/loopback/health). Manager decision: no AC-12 waiver; T-002A
(`prompts/fix-T-002-01.md`) revises the verifier and T-002 must then be re-reviewed. T-002 is
`BLOCKED`. RV2-SUG-001–005 are non-blocking follow-ups. Full findings:
`reports/reviews/RV-002.md`.

**T-002A review note (RV-003, 2026-12-13):** PASS with 2 non-blocking suggestions
(RV3-SUG-001–002; 0 blockers, 0 should-fix). The verifier now prunes the named generated subtrees
during traversal, tolerates dependency `.env` fixtures, and still fails on project `.env`/key files,
missing structure, empty leaves, and missing `.gitignore` patterns. Independently re-ran the
V-01–V-09 harness (9/9), the real-repository verifier twice (`STRUCTURE OK`, exit 0, identical
output, tree unchanged), and `pnpm run verify:structure` (exit 0). T-002 remains `BLOCKED` and
requires a separate re-review before it can be verified. PowerShell 7 remains NOT VERIFIED
(`pwsh` unavailable). Full findings: `reports/reviews/RV-003.md`.

**T-003 review note (RV-004, 2026-12-13):** PASS with 1 non-blocking suggestion (RV4-SUG-001;
0 blockers, 0 should-fix). Independently rebuilt and ran the test image (21 Pytest tests inside the
container, Ruff and strict mypy clean) and the runtime image (non-root uid 10001, `/health` 200 with
`no-store`, `/ready` 200, docs/OpenAPI 404, 404 error shape, loopback-only port, healthy
HEALTHCHECK). Fail-fast names `app_env` and never prints the sentinel. `pnpm run verify:structure`
exits 0. The only note: FastAPI transitively brings `opentelemetry-api` into the runtime image (no SDK
or exporter; no telemetry emitted) and it should be documented. PowerShell 7 remains NOT VERIFIED.
Full findings: `reports/reviews/RV-004.md`.

**T-002 re-review note (RV-005, 2026-12-13):** FAIL, but on a different criterion.
**RV2-BLK-001 / AC-12 is resolved**: `pnpm run verify:structure` exits 0 with `STRUCTURE OK`. The
re-review re-ran the T-002 suite on the unchanged `apps/web` content: lint, typecheck, 6 Vitest tests,
build, Docker `/health`/uid 1000/loopback all pass. **AC-6 fails**: the required
`pnpm --filter @applysmart/web test:e2e` command failed in 3/3 independent runs (2, 1, and 2 failed
tests) because the status-line assertions use the default 5 s timeout against a cold dev server with
5 parallel workers; `playwright test --workers=1` passes 5/5. Finding **RV5-SF-001** (SHOULD FIX):
raise the expect timeout and/or reduce workers, then re-review. The pinned Node 22 toolchain remains
NOT VERIFIED (no Node 22 install on the host). Full findings: `reports/reviews/RV-005.md`.

### 8.5 Verified tasks

| Task | Verified by | Date | Basis |
|---|---|---|---|
| T-001 | Manager, after RV-001 PASS | 2026-12-13 | Independent review + Manager final gate |
| T-002A | Manager, after RV-003 PASS | 2026-12-13 | Independent review + Manager final gate (harness 9/9, verifier exit 0 twice, `pnpm run verify:structure` exit 0) |
| T-003 | Manager, after RV-004 PASS | 2026-12-13 | Independent review + Manager final gate (21 Pytest tests in container, runtime health/readiness, uid 10001, loopback-only, fail-fast sentinel absent, structure verifier exit 0) |

No other task has been marked `VERIFIED`. T-002 remains `BLOCKED`: the re-review against the revised
verifier (RV-005) confirmed AC-12 is resolved but found a non-deterministic Playwright suite
(RV5-SF-001).

### 8.6 Review debt

| Item | Risk | Owner | Required before |
|---|---|---|---|
| Owner approval of proposed decisions | Building the wrong architecture | Owner | T-024/T-040 etc. |
| Git initialization/hosting | Local commits exist, but no remote is configured | Owner | Before publishing/collaboration |
| PowerShell 7 compatibility run | Verifier tested only on PS 5.1 | Platform Coder | When `pwsh` is available |
| Verifier coverage gaps SUG-001–SUG-004 | Narrow false-negative risk in structure checks | Platform Coder | Optional hardening task |
| T-001 verifier rejects post-install trees (RV2-BLK-001) | Blocks T-002 AC-12 and every later install/build task | Platform Coder | **Resolved by T-002A**; T-002 re-review pending |
| Web toolchain not run on pinned Node 22 | Host Node 24 may mask a Node-22-only incompatibility | Web Coder | T-002 re-review |
| RV2-SUG-001–005 | Stale README, generated `AGENTS.md`, workspace entry, unused Slot, floating Dockerfile syntax | Web Coder | Optional cleanup |
| RV3-SUG-001–002 | Missing combined pruning+secret harness case; report wording | Platform Coder | Optional cleanup |
| RV4-SUG-001 | FastAPI transitively pulls `opentelemetry-api` (no SDK/exporter); document and never add an exporter | AI Coder | T-004/T-049 |
| T-002 re-review | T-002 cannot be verified and blocks T-004 and the web critical path | Tester | Before T-004 |
| Target hardware/engine benchmark | Unmeasured performance model | Owner/AI lead | T-017 |
| Legal/privacy review | Retention/jurisdiction uncertainty | Owner/legal | T-008/T-011/T-050 |
| External repository license audit | Copyright/reuse risk | Owner/legal | Any reuse |
| Independent planning review | Blind spots in this plan | Owner/independent | Implementation start |
| Judge model and calibration capacity | Uncalibrated semantic metrics | Owner/AI lead | T-013E |
| Evaluation hardware and run frequency | Real-model gate cannot execute | Owner | T-017/T-048 |
| Approved thresholds and tolerances | Gate cannot be enforced honestly | Owner | T-013F and AI gates |
| Human annotation capacity | Gold labels and judge calibration incomplete | Owner | T-013/T-013E |

---

## 9. Anti-patterns that must fail review

- A Coder marking a task `VERIFIED`.
- Tests that assert only "status 200" while ignoring data, storage, or cleanup.
- Mock-only tests presented as proof of model quality.
- A prompt change without a new evaluation report.
- A "temporary" debug endpoint, verbose log, or bypass.
- A dependency added to save a few lines without review.
- A privacy claim contradicted by a log line, telemetry call, or persistent key.
- A security check disabled because it was inconvenient.
- A benchmark run on different hardware/model/prompt than reported.
- A required real-model evaluation silently replaced by a mock.
- A task marked `VERIFIED` while a mandatory evaluation is `NOT RUN`.
- A held-out or adversarial dataset used for prompt tuning.
- A threshold, expected output, or dataset edited to make a failing implementation pass.
- A metric reported as a point estimate without `n` or uncertainty.
- A metric computed by an evaluator that has no unit test.
- Playwright presented as AI quality evidence.
- An architecture component kept because it is "agentic" without an ablation that justifies its cost.
- A judge that evaluates its own model's output as the sole quality signal.
- Copying external code without a license decision.
- A review report that repeats the Coder's summary instead of independent evidence.
- Marking a task PASS with an open P0/P1/P2 finding.

---

## 10. Release review gate

Before public release, an independent reviewer must confirm:

1. All MVP MUST requirements are traced to evidence.
2. Security suite passes; no open P0/P1.
3. Privacy audit passes or residual risks are explicitly accepted.
4. Mandatory component, workflow, end-to-end AI, adversarial, and regression evaluations pass on
   held-out data against an approved baseline, with real-model evidence.
5. The A–E ablation report justifies the shipped architecture.
6. Benchmark report is reproducible and honest, with hardware, model, quantization, prompt, dataset,
   settings, sample sizes, and uncertainty.
7. Deployment hardening and runbook are tested.
8. No secrets, real data, telemetry, or debug endpoints.
9. All tasks are `VERIFIED` or explicitly deferred with owner approval.
10. No threshold, expected result, or dataset was weakened without an approved decision.
11. The owner approves the thresholds, license, hosting jurisdiction, and privacy notice.

The Manager records the final go/no-go in this file and `NOTES.md`. A release is not approved until
the independent reviewer's verdict is recorded.
