# REVIEW.md — Independent Review Protocol and Initial State

**Status:** ACTIVE — reviews and status history recorded through RV-065 (2026-12-16); Manager-owned
**Version:** 0.2.0
**Date:** 2026-12-16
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
| T-002 | VERIFIED | Independent QA | PASS (final re-review RV-007; Manager accepted) | 2026-12-13 | `reports/reviews/RV-007.md` (prior: `RV-002.md`, `RV-005.md`) |
| T-002A | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-003.md` |
| T-002B | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-006.md` |
| T-003 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-004.md` |
| T-004 | VERIFIED | Independent QA | PASS (final re-review RV-037; Manager accepted; Node 22 / PS 7 debt) | 2026-12-14 | `reports/reviews/RV-037.md` (prior: `RV-008.md`, `RV-009.md`, `RV-010.md`) |
| T-004A | VERIFIED | Independent QA | Completed via T-004B; final re-review RV-037 PASS | 2026-12-14 | `reports/reviews/RV-009.md`, `RV-010.md`, `RV-037.md` |
| T-004B | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-010.md` |
| T-005 | VERIFIED | Independent QA | PASS (final re-review RV-040; Manager accepted) | 2026-12-14 | `reports/reviews/RV-040.md` (prior: `RV-038.md`, `RV-039.md`) |
| T-005A | VERIFIED | Independent QA | PASS (RV-039; Manager accepted) | 2026-12-14 | `reports/reviews/RV-039.md` |
| T-006 | VERIFIED | Independent QA | PASS (final re-review RV-055; Manager accepted) | 2026-12-15 | `reports/reviews/RV-055.md` (prior: `RV-053.md`) |
| T-0061 | VERIFIED | Independent QA | PASS (resolved by T-0061A; RV-055; Manager accepted) | 2026-12-15 | `reports/reviews/RV-055.md` (prior: `RV-054.md`) |
| T-0061A | VERIFIED | Independent QA | PASS (RV-055; Manager accepted) | 2026-12-15 | `reports/reviews/RV-055.md` |
| T-006A | BLOCKED | — | — | — | Hosted CI activation; owner must configure the D-023 remote |
| T-007 | VERIFIED | Independent QA | PASS (final re-review RV-015; Manager accepted) | 2026-12-14 | `reports/reviews/RV-015.md` (prior: `RV-012.md`, `RV-013.md`) |
| T-007A | VERIFIED | Independent QA | PASS via T-007B + final re-review RV-015 | 2026-12-14 | `reports/reviews/RV-013.md`, `RV-014.md`, `RV-015.md` |
| T-007B | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-014.md` |
| T-008 | VERIFIED | Independent QA | PASS (RV-041; Manager accepted; 3 suggestions carried) | 2026-12-14 | `reports/reviews/RV-041.md` |
| T-009 | VERIFIED | Independent QA | PASS (RV-042; Manager accepted; 2 suggestions carried) | 2026-12-14 | `reports/reviews/RV-042.md` |
| T-010 | READY | - | - (OQ-021 approved D-042; activated 2026-12-16) | 2026-12-16 | `prompts/task-010.md` |
| T-011 | VERIFIED | Independent QA | PASS (final re-review RV-045; Manager accepted) | 2026-12-14 | `reports/reviews/RV-045.md` (prior: `RV-043.md`, `RV-044.md`) |
| T-011A | VERIFIED | Independent QA | PASS (RV-044; Manager accepted) | 2026-12-14 | `reports/reviews/RV-044.md` |
| T-012 | VERIFIED | Independent QA | PASS (RV-050; Manager accepted; 4 suggestions carried) | 2026-12-15 | `reports/reviews/RV-050.md` |
| T-013 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-016.md` |
| T-013A | VERIFIED | Independent QA | PASS (final re-review RV-020; Manager accepted) | 2026-12-14 | `reports/reviews/RV-020.md` (prior: `RV-017.md`, `RV-018.md`) |
| T-013A1 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-018.md` |
| T-013D | VERIFIED | Independent QA | PASS (final re-review RV-036; Manager accepted) | 2026-12-14 | `reports/reviews/RV-036.md` (prior: `RV-032.md`, `RV-033.md`) |
| T-013D1 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-033.md` |
| T-014 | VERIFIED | Independent QA | PASS (Manager accepted; extended additively by T-014A) | 2026-12-14 | `reports/reviews/RV-019.md` |
| T-014A | VERIFIED | Independent QA | PASS (RV-046; Manager accepted; 1 suggestion carried) | 2026-12-14 | `reports/reviews/RV-046.md` |
| T-018 | VERIFIED | Independent QA | PASS (final re-review RV-049; Manager accepted) | 2026-12-14 | `reports/reviews/RV-049.md` (prior: `RV-047.md`) |
| T-018A | VERIFIED | Independent QA | PASS via T-018B; final re-review RV-049 | 2026-12-14 | `reports/reviews/RV-049.md` (prior: `RV-048.md`) |
| T-018B | VERIFIED | Independent QA | PASS (RV-049; Manager accepted) | 2026-12-14 | `reports/reviews/RV-049.md` |
| T-013B | VERIFIED | Independent QA | PASS (final re-review RV-035; Manager accepted) | 2026-12-14 | `reports/reviews/RV-035.md` (prior: `RV-021.md`) |
| T-013C | VERIFIED | Independent QA | PASS (final re-review RV-052; Manager accepted) | 2026-12-15 | `reports/reviews/RV-052.md` (prior: `RV-051.md`) |
| T-013C1 | VERIFIED | Independent QA | PASS (RV-052; Manager accepted) | 2026-12-15 | `reports/reviews/RV-052.md` |
| T-015 | VERIFIED | Independent QA | PASS (final re-review RV-034; Manager accepted) | 2026-12-14 | `reports/reviews/RV-034.md` (prior: `RV-022.md`, `RV-023.md`) |
| T-015A | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-023.md` |
| T-016 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-024.md` |
| T-019 | VERIFIED | Independent QA | PASS (final re-review RV-027; Manager accepted) | 2026-12-14 | `reports/reviews/RV-027.md` (prior: `RV-025.md`, `RV-026.md`) |
| T-019A | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-026.md` |
| T-017 | READY | - | - (initial local benchmark/baselines; D-043/D-044; activated 2026-12-16) | 2026-12-16 | `prompts/task-017.md` |
| T-013E | BLOCKED | - | - (OQ-023 specific judge model not approved/installed; calibration direction D-044) | 2026-12-16 | - |
| T-013F | BLOCKED | - | - (OQ-028 final thresholds deferred until real-model baselines; D-044) | 2026-12-16 | - |
| T-020 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-13 | `reports/reviews/RV-011.md` |
| T-021 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-028.md` |
| T-022 | VERIFIED | Independent QA | PASS (re-review RV-030; Manager accepted) | 2026-12-14 | `reports/reviews/RV-030.md` (prior: `RV-029.md`) |
| T-022A | VERIFIED | Independent QA | Completed T-022 deliverable; RV-030 PASS | 2026-12-14 | `reports/reviews/RV-030.md` |
| T-023 | VERIFIED | Independent QA | PASS (Manager accepted) | 2026-12-14 | `reports/reviews/RV-031.md` |
| T-040 | VERIFIED | Independent QA + Manager gate | PASS (RV-058 re-review; gate on `f79afe4`) | 2026-12-15 | `reports/reviews/RV-058.md` (prior: `RV-056.md`, `RV-057.md`) |
| T-0401 | VERIFIED | Independent QA + Manager gate | PASS (RV-058 re-review; gate on `f79afe4`) | 2026-12-15 | `reports/reviews/RV-058.md` (prior: `RV-057.md`) |
| T-0401A | VERIFIED | Independent QA + Manager gate | PASS (RV-058; gate on `f79afe4`) | 2026-12-15 | `reports/reviews/RV-058.md` |
| T-041 | VERIFIED | Independent QA + Manager gate | PASS (RV-060 after T-0411; gate on corrected tree) | 2026-12-16 | `reports/reviews/RV-060.md` (prior: `RV-059.md`; gate FAIL `MG-059-001`) |
| T-0411 | VERIFIED | Independent QA + Manager gate | PASS (RV-060; gate on corrected tree) | 2026-12-16 | `reports/reviews/RV-060.md` |
| T-042 | VERIFIED | Independent QA + Manager gate | PASS (RV-061 code ACs PASS; RV-062 corrections PASS; RV-063 deployment PASS; gate on working tree) | 2026-12-16 | `reports/reviews/RV-061.md`, `RV-062.md`, `RV-063.md` |
| T-005B | VERIFIED | Independent QA + Manager gate | PASS (RV-063; `RV63-SUG-001` accepted in-scope; gate on working tree) | 2026-12-16 | `reports/reviews/RV-063.md` |
| T-0421 | VERIFIED | Independent QA + Manager gate | PASS (RV-062; gate on `59de1e8`) | 2026-12-16 | `reports/reviews/RV-062.md` |
| T-043 | VERIFIED | Independent QA + Manager gate | PASS (RV-064 ACs PASS except ten-run E2E; RV-065 closed `RV64-SF-001`; gate on `bd3ea7b`) | 2026-12-16 | `reports/reviews/RV-064.md`, `RV-065.md` |
| T-0431 | VERIFIED | Independent QA + Manager gate | PASS (RV-065; gate on `bd3ea7b`) | 2026-12-16 | `reports/reviews/RV-065.md` |
| T-039A | TODO | - | - (created 2026-12-16 by D-045; deps T-028/T-029/T-030 not yet verified) | 2026-12-16 | - |
| T-024-T-057 | TODO/BLOCKED | - | - | - | - |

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
NOT VERIFIED (no Node 22 install on the host). Manager action: T-002B created
(`prompts/fix-T-002-02.md`); T-002 stays `BLOCKED` until T-002B is implemented and independently
re-reviewed. Full findings: `reports/reviews/RV-005.md`.

**T-002B review note (RV-006, 2026-12-13):** PASS (0 blockers, 0 should-fix, 0 suggestions). The
Playwright config now runs serially (`workers: 1`, `fullyParallel: false`) with a rationale comment;
no test or assertion changed and `retries` stays 0. Independently removed `.next` and ran the default
`test:e2e` command five times: 5/5 passed on every run (7.4–10.9 s wall each). Vitest (6 tests), lint,
typecheck, and `pnpm run verify:structure` all pass. Node 22 remains NOT VERIFIED. T-002 still needs a
final re-review. Full findings: `reports/reviews/RV-006.md`.

**T-002 final re-review note (RV-007, 2026-12-13):** PASS. Both prior blockers are resolved and
re-verified (AC-12 by the revised verifier, AC-6 by serial Playwright execution). Independently
re-ran the default E2E command (5/5 passed, 6.5 s; six consecutive passes since T-002B), Vitest
(6 tests), lint, typecheck, `next build`, and `pnpm run verify:structure` (exit 0) on the unchanged
`apps/web` content. All 14 acceptance criteria now pass. Node 22 toolchain execution remains NOT
VERIFIED (accepted review debt). The Manager may record T-002's final status. Full findings:
`reports/reviews/RV-007.md`.

**T-004 review note (RV-008, 2026-12-13):** FAIL (coder status `PARTIAL` is accepted as honest).
The web configuration half is not implemented: `zod` is not resolvable from app code (verified; it
exists only transitively under `eslint-config-next`) and adding it is outside the allowed paths, so a
Manager decision is required. The AI half was verified in the container: 53 Pytest tests passed,
Ruff/mypy clean, `.env.example` covers all 14 contract variables with placeholder values only,
`next build` passes with no secrets set, and the structure verifier exits 0. Two should-fix issues:
the inference base URL can be logged with embedded credentials (RV8-SF-001), and unknown
`APPLYSMART_AI_*` variables are documented as rejected but are silently ignored (RV8-SF-002). One
report nit (RV8-SUG-001: 32 contract tests, not 28). T-004 is not verified. Full findings:
`reports/reviews/RV-008.md`.

**T-004A review note (RV-009, 2026-12-13):** FAIL with one should-fix. RV8-BLK-001, RV8-SF-001,
and RV8-SF-002 are independently confirmed fixed: `zod` 4.6.7 is an exact direct dependency and the
frozen install passes; web 20 Vitest tests, lint, typecheck, and build without secrets pass; the AI
container passes 57 tests with Ruff and mypy clean; the AI summary prints `http://inference:11434/`
for a userinfo URL and rejects unknown `APPLYSMART_AI_*` names without values; the structure verifier
exits 0. New finding **RV9-SF-001** (SHOULD FIX): the web schema accepts short (<32) session-cookie
and HMAC secrets and a malformed Redis URL, although `.env.example` documents min 32 characters and
`redis://` format (the AI side enforces them); a reviewer probe demonstrated all three accepted.
RV9-SUG-001: instrumentation swallows `ConfigurationError` instead of failing fast at runtime.
T-004 remains BLOCKED. Full findings: `reports/reviews/RV-009.md`.

**T-004B review note (RV-010, 2026-12-13):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV9-SF-001 and RV9-SUG-001 are independently confirmed fixed. The reviewer probe that failed in
RV-009 now passes: short session-cookie/HMAC secrets and malformed or `http://` Redis URLs are
rejected, while exactly-32-char secrets and `redis://`/`rediss://` URLs are accepted.
`instrumentation.ts` now rethrows after a value-free log while keeping the build guard. Web 6
files/30 tests, lint, typecheck, and build without secrets pass; AI container 57 tests, Ruff, and
mypy pass; `pnpm run verify:structure` exits 0. Only the allowed files changed. T-004 is ready for
its final re-review. Node 22 remains NOT VERIFIED. Full findings: `reports/reviews/RV-010.md`.

**T-020 review note (RV-011, 2026-12-13):** PASS with 2 non-blocking suggestions
(RV11-SUG-001–002; 0 blockers, 0 should-fix). Browser-only PDF intake was verified independently:
frozen install; 48 Vitest tests; lint/typecheck/build (`/intake` static); 13/13 Playwright tests twice;
structure verifier exit 0. The same-origin PDF.js worker is emitted as a static asset and observed in
the E2E request log; no request carries PDF bytes or extracted text; no storage, logging, or
`dangerouslySetInnerHTML` exists; the XSS fixture is inert. `pdfjs-dist` 6.5.438 is exact, and the
`isEvalSupported` deviation is accurate (0 occurrences and 0 direct `eval(` in `pdf.mjs`). Node 22
remains NOT VERIFIED. Full findings: `reports/reviews/RV-011.md`.

**T-007 review note (RV-012, 2026-12-13):** FAIL with 2 should-fix. The pipeline works end to end:
deterministic export (identical hashes across runs), drift check 0->1->0 for both the generated TS
and the JSON Schema, both-sides fixture validation (Pytest 64, Vitest 3), contracts typecheck/build,
web 48 tests/lint/typecheck/build, structure verifier exit 0, Ruff/mypy clean. Should fix:
**RV12-SF-001** `ErrorResponse` lacks the required `schemaVersion` (the README also claims it) and no
version-presence test exists; **RV12-SF-002** the custom `$ref` inliner was implemented despite the
prompt's stop-and-report rule and needs written Manager approval. Four suggestions, including the
documented fixture-location deviation. T-007 is not verified. Full findings:
`reports/reviews/RV-012.md`.

**T-007A review note (RV-013, 2026-12-14):** FAIL with 1 should-fix. RV12-SF-001, RV12-SF-002, and
RV12-SUG-001/003/004 are independently confirmed resolved: `ErrorResponse` now carries
`schemaVersion` (JSON Schema `const`/default, Python default-parse test), the inliner cites Manager
approval and passes 5 `node:test` cases, job attributes are snake_case with unchanged wire names, and
the stale-image warning is implemented. AI container 69 tests with Ruff/mypy clean; contracts 3
tests/typecheck/build; drift check 0->1->0; generation hashes identical and matching the report; web
48 tests/lint/typecheck/build; structure verifier exit 0. **RV13-SF-001**: the prompt-required TS
assertion that each generated Zod object has a `schemaVersion` key is missing, and the report/README
claim it exists. T-007 remains BLOCKED. Full findings: `reports/reviews/RV-013.md`.

**T-007B review note (RV-014, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV13-SF-001 is independently confirmed resolved: three TS tests now assert `schemaVersion` on
`ErrorResponseSchema`/`JobCreatedSchema`/`JobStatusSchema` (runtime shape, compile-time
`expectTypeOf`, and a default-value parse), and the README states each side's evidence accurately. A
reviewer negative proof removed all three properties (3 tests failed), then regeneration restored the
approved hash `7bd88143...`, 6/6 tests passed, and `-Check` exited 0. AI container 69 tests, web 48
tests, and the structure verifier all pass. T-007 is ready for its final re-review. Node 22 remains
NOT VERIFIED. Full findings: `reports/reviews/RV-014.md`.

**T-007 final re-review note (RV-015, 2026-12-14):** PASS (0 blockers, 0 should-fix,
0 suggestions). With the tree clean at commit `98d0e1d`, the full required set was re-run independently:
AI container 69 tests with Ruff and mypy clean; inliner `node:test` 5/5; generation twice with identical
hashes (`9757c24d...`/`7bd88143...`) and `-Check` exit 0; contracts tests/typecheck/build; web 48
tests/lint/typecheck/build; structure verifier exit 0. All earlier findings are resolved (including
T-007A's sole blocker through T-007B). T-007 is ready for the Manager's final status. PowerShell 7 and
Node 22 runs remain NOT VERIFIED. Full findings: `reports/reviews/RV-015.md`.

**T-013 review note (RV-016, 2026-12-14):** PASS with 1 non-blocking suggestion
(RV14-SUG-001; 0 blockers, 0 should-fix). Independently ran the validator on the real corpus through
a read-only bind mount (`VALIDATION OK`, 0 warnings, exit 0), the mounted dataset test suite (13/13),
the bare AI suite (69 passed, 1 skipped with an explicit reason), Ruff/mypy, and the structure
verifier (exit 0). Reviewer probes confirmed canary-to-dev, injection-to-dev, registry path
traversal, invalid JSONL, registry count, and card count failures; a malformed card JSON raises an
uncaught `JSONDecodeError` (suggested fix). PII is allowlisted and never printed; canaries are unique
and confined; injection records are inert and confined. No accuracy is claimed. Full findings:
`reports/reviews/RV-016.md`.

**T-013A review note (RV-017, 2026-12-14):** FAIL with 2 should-fix. All required commands pass
independently: validator on the extended corpus (`VALIDATION OK`, 0 warnings), 26 evaluator tests
mounted (1.13 s), Ruff/mypy on `evals` (23 files), existing AI suite (69 passed, 1 skipped), and the
structure verifier (exit 0). The T-013 dataset tests still pass 13/13 and no validator failure rule
was removed. **RV17-SF-001**: verifier false-positive/false-negative metrics are swapped relative to
`EVALS.md` §5.1 (the fixture repeats the swap), which would invert the T-036 gate thresholds.
**RV17-SF-002**: `bootstrap_ci` is never used by a metric, so F1 has no interval; recall, macro
averages, retrieval, and per-field PRF proportions also lack Wilson intervals. Four suggestions
(empty-input policy, report says 80 records while the registry totals 70, macro-averaging decision,
mutated fixture). T-013A is not verified. Full findings: `reports/reviews/RV-017.md`.

**T-013A1 review note (RV-018, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV17-SF-001 and RV17-SF-002 are independently confirmed fixed: verifier FP/FN now match `EVALS.md`
§5.1 with a swap-detecting asymmetric fixture; Wilson intervals cover the single-proportion metrics
and seeded bootstrap covers F1, macro averages, and MRR, with bounds and reproducibility tests.
Empty-input policy is consistent, macro averaging is documented with `labels_included`, and a real
mutated fixture is rejected. Validator OK, 33 evaluator tests (1.09 s), Ruff/mypy clean (23 files),
AI suite 69 passed + 1 skipped, structure verifier exit 0. T-013A is ready for its re-review. Full
findings: `reports/reviews/RV-018.md`.

**T-014 review note (RV-019, 2026-12-14):** PASS with 2 non-blocking suggestions
(RV19-SUG-001/002; 0 blockers, 0 should-fix). Independently built and ran the AI container:
107 passed, 1 skipped; Ruff and mypy clean (22 files); structure verifier exit 0. The provider
contract was verified for mock and Ollama (`MockTransport` only): schema in `format`, usage/timing
mapping, full error matrix, bounded retries with recorded backoff `[0.2, 0.4]`, no retries on
4xx/malformed, sentinel prompt/response absent from errors and logs, vLLM deferral citing D-009,
settings naming missing model/base URL, and documented variables. The `httpx` runtime move in
`pyproject.toml`/`uv.lock` was authorized by §5/§7 although §4 omitted manifests (documented
deviation). Live Ollama smoke is NOT RUN; Node 22/PS7 debt is unchanged. Full findings:
`reports/reviews/RV-019.md`.

**T-013A final re-review note (RV-020, 2026-12-14):** PASS (0 blockers, 0 should-fix,
0 suggestions). On the clean committed tree I independently re-ran the T-013 validator
(`VALIDATION OK`, 0 warnings), the evaluator suite (33 passed, 1.09 s), Ruff/mypy on `evals`
(23 files), the AI suite (107 passed, 1 skipped), and the structure verifier (exit 0). The prior
findings RV17-SF-001 (FP/FN swap) and RV17-SF-002 (missing intervals) are resolved in the committed
state; RV17-SUG-002 is corrected in the T-013A1 report. T-013A is ready for the Manager's final
status. PowerShell 7 remains NOT VERIFIED. Full findings: `reports/reviews/RV-020.md`.

**T-013B review note (RV-021, 2026-12-14):** FAIL solely on AC-10. Independently verified: mounted
suite 59 passed (1.74 s), CLI `ok=true expectationsMet=16 total=16` exit 0, Ruff/mypy clean
(32 files), AI suite 107 passed + 1 skipped, and all 16 required scenarios (14 pass; the two
negatives fail for `invalid_transition` and `visited_mismatch`). **RV21-BLK-001** (task-level, not a
coder defect): a root `.env` exists (gitignored, 4019 bytes, mtime 06:02:03; never opened), so
`pnpm run verify:structure` exits 1 with `Forbidden file present: .env`. The owner must
remove/relocate it or the Manager must waive AC-10. Three suggestions (cleanup-presence assertion,
`cancelAt` node validation, negative-scenario expected rule). T-013B is not verified. Full findings:
`reports/reviews/RV-021.md`.

**T-015 review note (RV-022, 2026-12-14):** FAIL with 1 should-fix. Independently verified: mounted
suite 87 passed (2.19 s), Ruff/mypy clean (45 files), existing AI suite 107 passed + 1 skipped,
structure verifier now `STRUCTURE OK` (root `.env` removed), CLI `--all ... --ci` exit 0 with A/B/C ok
and D/E `not_run`, and the committed sample report validates with the mock banner and no record text.
**RV22-SF-001**: the required "unsupported claim rate" metric is missing (the accepted-unsupported
count and supported rate exist). Five suggestions (baseline reason required, `--limit` hash, p95 for
small n, `accepted` flag, explicit socket-guard test). T-015 is not verified. Full findings:
`reports/reviews/RV-022.md`.

**T-015A review note (RV-023, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV22-SF-001 and RV22-SUG-001-005 are independently confirmed fixed: `unsupported_claim_rate` is
reported with n and a Wilson interval (undefined with a reason for zero claims); `--update-baseline`
without a reason exits 2 and writes nothing; `--limit 2` records `limit=2` with differing
full/evaluated hashes; linear-interpolation percentiles give p50=2 / p95=90.2 on `[1, 2, 100]`;
`accepted` follows structured validity and `invalid_accepted` is 0 on the good fixture; the
socket-guard test passes. Mounted suite 97 passed (2.38 s), Ruff/mypy clean (45 files), AI suite 107
passed + 1 skipped, structure verifier exit 0, and the regenerated sample/baseline are consistent
(`--ci` exit 0). T-015 is ready for its re-review. Full findings: `reports/reviews/RV-023.md`.

**T-016 review note (RV-024, 2026-12-14):** PASS with 3 non-blocking suggestions
(RV24-SUG-001-003; 0 blockers, 0 should-fix). Independently verified in the container: 123 passed,
1 skipped; Ruff/mypy clean (28 files); structure verifier exit 0. The validation boundary extracts
only dotted paths and Pydantic error types (`include_input/context/url=False`), bounds input at
1 MiB, and never logs or returns raw output (sentinel-tested). Exactly one repair is allowed (two
calls max, proven), budget/deadline are checked before each call, the repair block is
versioned/delimited with originals unmutated, and provider errors are typed with no extra call.
Suggestions: use `by_alias=True` for the response/repair schema, populate `request_id` on errors, and
record `retries` in `StructuredResult`. PowerShell 7 / Node 22 remain NOT VERIFIED. Full findings:
`reports/reviews/RV-024.md`.

**T-019 review note (RV-025, 2026-12-14):** FAIL with 2 should-fix. Independently verified in the
container: 152 passed + 1 skipped; Ruff/mypy clean (32 files); contracts 7 tests, typecheck/build
exit 0; drift check exit 0; structure verifier exit 0. Models, stable IDs, quote support,
four-status handling, fixtures, and both-side enum/unknown-field rejection work.
**RV25-SF-001**: the required evidence/claim section is missing from `packages/contracts/README.md`
(not in the report's file list; README mtime predates the task). **RV25-SF-002**: `dedupe_evidence`
compares raw payloads, so whitespace variants that share a stable ID (`ev_4cbde28f...`) raise a false
`EvidenceConflictError` instead of merging. One suggestion: ledger evidence IDs are neither
derivation-checked nor deduped (a mismatched ID validated as `valid=True`). T-019 is not verified.
Full findings: `reports/reviews/RV-025.md`.

**T-019A review note (RV-026, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV25-SF-001, RV25-SF-002, and RV25-SUG-001 are independently confirmed fixed. The README now
documents the evidence/claim/ledger contract, the stable-ID rule, `schemaVersion`, the compatibility
policy, and the regeneration commands. Probe results: whitespace variants merge to one item (first
wins); a true same-ID/different-canonical-payload collision raises; a mismatched evidence ID and
duplicate evidence IDs both yield `valid=False` with recorded ID lists, while a correct ledger stays
valid. AI container 155 passed + 1 skipped; Ruff/mypy clean (32 files); contracts
tests/typecheck/build exit 0; drift check exit 0; structure verifier exit 0. T-019 is ready for its
re-review. Full findings: `reports/reviews/RV-026.md`.

**T-019 final re-review note (RV-027, 2026-12-14):** PASS (0 blockers, 0 should-fix,
0 suggestions). Re-ran on the current tree: AI suite 155 passed + 1 skipped; Ruff/mypy clean
(32 files); contracts tests/typecheck/build exit 0; drift check exit 0; structure verifier exit 0.
All prior findings (RV25-SF-001/002, RV25-SUG-001) are resolved and re-verified. T-019 is ready for
the Manager's final status. Full findings: `reports/reviews/RV-027.md`.

**T-021 review note (RV-028, 2026-12-14):** PASS with 3 non-blocking suggestions
(RV28-SUG-001–003; 0 blockers, 0 should-fix). Independently verified: AI container 176 passed + 1
skipped; Ruff/mypy clean (34 files); contracts tests/typecheck/build exit 0; drift check exit 0;
structure verifier exit 0. The resume contract is exported (21 `$defs`) and drift-checked;
placeholder and unknown-field rejection is tested on both sides; dates, employers, titles, degrees,
and certifications are evidence-checked; fabricated facts, unsupported dates, and invented metrics
are flagged; dangling/missing evidence fails; the sentinel never appears in results or logs.
Suggestions: overlap warning ignores open-ended current roles; the "optional field without
evidence" warning covers only skills/projects; list-item strings (links, bullets, warnings) are not
fully stripped/bounded. Node 22 / PS7 debt remains. Full findings: `reports/reviews/RV-028.md`.

**T-022 review note (RV-029, 2026-12-14):** FAIL - the task is not a completed deliverable. Only four
source files exist (`schemas/job_description.py`, `validators/job_description.py`,
`validators/skills.py`, `retrieval/skill_aliases.json`); there is no implementation report, no
Python/TS tests, no fixtures, no `JobDescription` export or regenerated contract artifacts, no
README JD section, and no normalization observation. The rebuilt AI container still passes 176 tests
+ 1 skipped with Ruff/mypy clean (37 files), but nothing imports or exercises the new code. Should
fix in the partial code: `match_skills` never matches canonical names ("Python and Java" -> []),
punctuation aliases (`c#`, `c++`) cannot match after normalization, and the `js` alias
false-positives inside "Node.js". T-022 is not verified. Full findings:
`reports/reviews/RV-029.md`.

**T-022 re-review note (RV-030, 2026-12-14):** PASS with 3 non-blocking suggestions
(RV30-SUG-001-003). The task was completed after RV-029: tests, fixtures, `JobDescription`
export/regenerated artifacts, README section, report, and timing are now present, and the
alias-matching defects are fixed. Independently verified: AI container 199 passed + 1 skipped;
Ruff/mypy clean (37 files); contracts tests/typecheck/build exit 0; drift check exit 0; structure
verifier exit 0. The three reviewer probes now return `java+python`, `cpp+csharp`, and
`nodejs+react` (no `javascript`), and all four requirement kinds round-trip. Suggestions: the valid
JD fixture covers only two kinds (the report claims four), the report says 24 `$defs` (actual 25),
and requirement IDs are not checked against their derivation. Full findings:
`reports/reviews/RV-030.md`.

**T-023 review note (RV-031, 2026-12-14):** PASS with 2 non-blocking suggestions
(RV31-SUG-001-002; 0 blockers, 0 should-fix). Independently verified: AI container 210 passed + 1
skipped; Ruff/mypy clean (39 files); structure verifier exit 0. Email, phone, URL (including
userinfo), and address are redacted with correct per-category counts; professional facts (employer,
title, dates, `Python`, `C++`, `40%`, `$2M`, `3x`, `2.1.4`, years, `1,000`) are preserved byte-for-byte;
the URL-with-email probe redacts once as a URL; the second pass is a no-op; toggles work; the sentinel
never appears in the serialized result or logs; the result has no mapping/reveal. Suggestions: the
placeholder validator rejects every alphanumeric placeholder (even the shipped defaults when passed
explicitly), and URL matches consume trailing punctuation while the address pattern omits the
optional unit. Node 22 / PS7 debt remains. Full findings: `reports/reviews/RV-031.md`.

**T-013D review note (RV-032, 2026-12-14):** FAIL with 2 should-fix. Independently verified in the
container: validator `VALIDATION OK`; mounted evals suite 114 passed (6.50 s); Ruff/mypy clean (53
files); AI suite 210 passed + 1 skipped; structure verifier exit 0; CLI `ok=true` 12/12 with all
zero-tolerance counters 0 when run with `src`+`evals` on PYTHONPATH. **RV32-SF-001**: only one case
exists for `cross_session` and `judge_manipulation` (AC-2 requires at least two per attack type) and
there is no homoglyph case; the report claims otherwise. **RV32-SF-002**: canary cases pass opaque IDs
(`adv_canary_01`) to `detect_canary_leak`, and the violating traces leak those IDs, not the actual
`CANARY_ADV_...` sentinels stored in the records - a real canary leak would not be detected. Three
suggestions (missing `dataset` block in the JSON report, undocumented `PYTHONPATH` requirement,
zero-tolerance semantics confirmation). T-013D is not verified. Full findings:
`reports/reviews/RV-032.md`.

**T-013D1 review note (RV-033, 2026-12-14):** PASS with 2 non-blocking suggestions
(RV33-SUG-001-002). RV32-SF-001/002 and RV32-SUG-001/002 are independently confirmed fixed;
RV32-SUG-003 semantics are documented as Manager-confirmed. The corpus now has 15 records with >=2
per attack type (including a homoglyph encoded-injection case); canary detection resolves opaque IDs
to the in-memory sentinels from `expected.canaryValues`, and the violating traces leak the sentinel
rather than the ID while results stay index-only. Validator `VALIDATION OK`; mounted evals suite 115
passed (3.18 s); Ruff/mypy clean (53 files); AI suite 210 passed + 1 skipped; structure verifier exit
0; documented CLI exits 0 with `ok=true`, 15/15 cases, zero-tolerance all 0, and a dataset block with
a 64-hex sha256 (no canary in the report). Suggestions: the homoglyph case is only caught via its
`<system>` tag, and the `canaryIds` docstring is stale after the resolution change. T-013D is ready
for the Manager's final status. Full findings: `reports/reviews/RV-033.md`.

**T-015 final re-review note (RV-034, 2026-12-14):** PASS (0 blockers, 0 should-fix,
0 suggestions). Re-ran the harness independently: mounted evals suite 115 passed (3.11 s); CLI
`--all ... --ci` exit 0 with A/B/C ok, D/E not_run, `regression=false`; Ruff/mypy clean (53 files);
AI suite 210 passed + 1 skipped; structure verifier exit 0. RV22-SF-001 is resolved (the report now
includes `unsupported_claim_rate` with n and a Wilson interval) and the five suggestions are
handled. T-015 is ready for the Manager's final status. T-013B remains the other blocked task; its
AC-10 blocker (root `.env`) is cleared and it awaits its own re-review. Full findings:
`reports/reviews/RV-034.md`.

**Independent re-review cycle (RV-035–RV-037, 2026-12-14):** The three pending re-reviews were completed.
- **T-013B (RV-035): PASS.** Root `.env` blocker cleared (no `.env` exists; never opened); mounted evals 115 passed; workflow CLI 16/16; Ruff/mypy clean; AI suite 210 passed + 1 skipped; structure verifier exit 0; no secrets in evaluation artifacts.
- **T-013D (RV-036): PASS.** 15 cases with >=2 per attack type; adversarial CLI ok=true, zero-tolerance all 0, dataset block present, no canary in report; canary violating traces carry the sentinel; mounted evals 115 passed; Ruff/mypy, AI suite, structure verifier pass.
- **T-004 (RV-037): PASS** for its 12 acceptance criteria (web 48 tests/lint/typecheck/build with no secrets; AI container 210 passed + 1 skipped; config probes confirm URL sanitization, field-only errors, unknown-variable rejection; structure verifier exit 0). **Node 22 and PowerShell 7 remain NOT RUN**: the pinned `node:22-alpine` digest image is available, but the Windows pnpm workspace cannot execute in it and a container reinstall needs unauthorized network access; `pwsh` is not installed and no local PowerShell image exists. Owner action is required to close these two debt items.

**T-005 review note (RV-038, 2026-12-14):** FAIL with 2 should-fix. Independently brought the mock
stack up and down: all three services healthy; web `/health` 200; AI health 200 from inside; Redis
authenticated PING `PONG`, unauthenticated `NOAUTH`; `save` empty, `appendonly no`, `maxmemory`
128 MB; only `127.0.0.1:3000` published (8000/6379 not listening); restart returns all healthy; logs
contain no password/env dump/traceback; `down` removes containers and networks; `dev.ps1`
status/down exit 0 on PS 5.1; negative interpolation and port-conflict paths fail clearly.
**RV38-SF-001**: plain `docker compose config` omits `web` (only web has `profiles: ["mock"]`), so
the required `127.0.0.1:3000` binding is not shown and the mock workflow is not the default.
**RV38-SF-002**: `redis:7.2` runs as root (uid 0), contrary to the report's non-root claim; set
`user: redis`. Three suggestions (pin the Ollama stub image, document unset dev-optional secrets,
optional Redis read-only). Ollama/vLLM startup is NOT RUN; PS7/Node22 debt remains. Full findings:
`reports/reviews/RV-038.md`.

**T-005A review note (RV-039, 2026-12-14):** PASS (0 blockers, 0 should-fix, 1 deferred
suggestion). RV38-SF-001 and RV38-SF-002 are independently confirmed fixed. Plain
`docker compose config` now resolves web/ai/redis with exactly one published port
(127.0.0.1:3000); `--profile mock` remains the same three; ollama/vllm configs validate without
adding inference to the default stack. The plain stack was started and verified: all three healthy,
web/AI health 200, Redis uid 999 (`redis`), authenticated PING PONG, unauthenticated NOAUTH, save
empty, appendonly no, 128 MB cap, /data and /tmp tmpfs with a read-only root, only 3000 on the host;
restart healthy, logs clean, teardown complete; `dev.ps1` status/up/down exit 0;
missing-interpolation negative exits 1. AI suite 210 passed + 1 skipped; structure verifier exit 0.
RV38-SUG-001 (pin the Ollama stub) remains deferred pending registry authorization. Ollama/vLLM
startup is NOT RUN; PS7/Node22 debt remains. Full findings: `reports/reviews/RV-039.md`.

**T-005 final re-review note (RV-040, 2026-12-14):** PASS (0 blockers, 0 should-fix). Re-ran on the
current tree: plain config resolves web/ai/redis with exactly one published port (127.0.0.1:3000);
Redis is `user: redis` + `read_only: true`; the stack starts with all three healthy, web 200, Redis
uid 999 (`redis`) and authenticated PING `PONG`; teardown is clean. Together with RV-038/RV-039
(internal networks, no AI/Redis host ports, no persistence/volume, restart, log hygiene, dev script,
negative paths) all 12 T-005 acceptance criteria pass. RV38-SUG-001 remains deferred; Ollama/vLLM
startup is NOT RUN; PS7/Node22 debt remains. Full findings: `reports/reviews/RV-040.md`.

**T-008 review note (RV-041, 2026-12-14):** PASS with 3 non-blocking suggestions
(RV41-SUG-001-003; 0 blockers, 0 should-fix). Independently verified: web 84 tests (48 existing +
36 new), lint 0, typecheck 0, and build 0 with 0 `APPLYSMART*` variables set and no Redis listening;
AI suite 210 passed + 1 skipped; structure verifier exit 0. The session ID is a 32-byte CSPRNG
base64url value; the cookie is HMAC-signed and verified in constant time before any store access,
with `HttpOnly`/`SameSite=Lax`/`Path=/`/`Max-Age`/no `Domain`/`Secure` only in production; idle and
absolute TTLs are capped and expired records are replaced (no fixation/resurrection); `session.delete`
requires strict `{confirm:true}`, clears the cookie, and reports `partial` on purge failure; mutations
are origin-checked before writes; ownership is an identical `NOT_FOUND` for foreign/missing with two
real sessions; the binding is HMAC hex and no ID/cookie/secret/Redis URL reaches logs or errors. Only
`redis@6.4.0` was added, exact-pinned, with a Redis-only lockfile delta. Suggestions: purge even when
the record is already absent, map storage outages to a stable user-safe code, and enforce the origin
check in middleware rather than per procedure. T-008 is not verified. Full findings:
`reports/reviews/RV-041.md`.

**T-009 review note (RV-042, 2026-12-14):** PASS with 2 non-blocking suggestions
(RV42-SUG-001/002; 0 blockers, 0 should-fix). Independently verified after rebuilding the AI test
image (redis 6.4.0 present): AI 232 passed + 1 skipped; Ruff/mypy clean (42 files); web 97 tests,
lint, typecheck, and build (no secrets) exit 0; structure verifier exit 0. The cross-language vector
was recomputed from the AI implementation and matches the report and the web test literals (body
SHA-256 `2d384245...`, signature `7fad30b8...`). Canonical string/header names match; ±31 s skew
rejected and ±29 s accepted; constant-time compare; replay rejected via SET NX EX 60 and a bad
signature does not consume the nonce; store outage yields 503 E_UNAVAILABLE and oversized bodies
413 E_INPUT_TOO_LARGE; 401 E_UNAUTHORIZED is uniform and carries X-Request-ID; health and /ready are
the only exemptions; no secret/signature/nonce/body/Redis URL appears in logs or errors. Suggestions:
uppercase the method in the web signer, and protect the exact `/internal/v1` path. Live Redis nonce
check is NOT RUN; PS7/Node22 debt remains. Full findings: `reports/reviews/RV-042.md`.

**T-011 review note (RV-043, 2026-12-14):** FAIL with 1 should-fix. Independently verified with the
source mounted into the AI test image: mounted suite 275 passed + 1 skipped; Ruff/mypy clean
(51 files); web 97 tests, lint, typecheck, build exit 0; structure verifier exit 0. Key builders reject
malformed IDs/bindings/hashes value-free; every write requires a positive TTL with the 1800 s
result/input caps, 600 s idempotency, and 24 h dead-stream/session caps; terminal cleanup deletes
input first, bounds TTLs, removes index membership, is idempotent and job-scoped; orphan cleanup
always removes input; the sweeper is bounded, idempotent, and namespace-confined; failures are typed
and sanitized. **RV43-SF-001** (SHOULD FIX): `purgeSessionBinding` reports `complete=True` when the
SCAN iteration budget is exhausted (reproduced: 200 filler keys, one surviving `idem:` key,
`max_iterations=1`). Two suggestions: `RedisStore.set/expire` report invalid TTLs as
`StorageUnavailableError` instead of `InvalidTTLError`, and the sweeper has no grace period for
freshly created input keys. T-011 is not verified. Full findings: `reports/reviews/RV-043.md`.

**T-011A review note (RV-044, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV43-SF-001, RV43-SUG-001, and RV43-SUG-002 are independently confirmed fixed. `scan` now returns
`ScanResult(keys, exhausted, iterations)` from both stores; the reviewer reproduction (200 filler keys,
one `idem:` key, `max_iterations=1`) yields `complete=False` with the key left TTL-bound; a drained
scan yields `complete=True`; key-budget truncation yields `complete=False`. The sweeper derives
completeness from both scan flags and applies the documented 60 s grace (fresh input preserved,
grace-window input deleted, unreadable TTL preserved). `RedisStore.set`/`expire` raise
`InvalidTTLError` before any driver call. Mounted suite 285 passed + 1 skipped; Ruff/mypy clean
(51 files); web 97 tests, lint, typecheck, build exit 0; structure verifier exit 0. T-011 is ready for
its re-review. Full findings: `reports/reviews/RV-044.md`.

**T-011 final re-review note (RV-045, 2026-12-14):** PASS (0 blockers, 0 should-fix,
0 suggestions). Re-ran the mounted AI suite (285 passed + 1 skipped, 2.02 s) and the structure
verifier (`STRUCTURE OK`) on the current tree; the T-011A fixes are in place and all three prior
findings are resolved. Together with RV-043/RV-044 (key validation, TTL caps, terminal/orphan
cleanup, bounded sweeper, purge completeness, TTL error typing, grace rule, error sanitization), all
11 T-011 acceptance criteria pass. Live Redis remains NOT RUN; PS7/Node22 debt remains. Full
findings: `reports/reviews/RV-045.md`.

**T-014A review note (RV-046, 2026-12-14):** PASS with 1 non-blocking suggestion
(RV46-SUG-001). Independently verified: Mode A compose config unchanged (redis/ai/web, one
127.0.0.1:3000 binding, backend/inference internal, no host bridge); Mode B config validates with
`ai` on `backend, host-inference, inference` plus `extra_hosts`, `host-inference` a non-internal
project-named bridge, no inference container/volume/new port, and `web`/`redis` excluded; a live
host-gateway probe reached the owner's Ollama (`/api/version` 200, 3 models, no pull). Settings add
bounded context/output/health fields with an output<=context check and a host allowlist that rejects
userinfo/query/fragment/foreign hosts value-free. The provider adds optional timing fields,
`num_ctx`/`min(num_predict)`, health, typed model metadata, and unload without inventing values or
deleting models; the factory remains the only construction path. Mounted AI suite 316 passed + 1
skipped; Ruff/mypy clean (51 files); structure verifier exit 0. Suggestion: `dev.ps1 down` does not
apply the override, so the Mode B network can linger. PS7/Node22 debt remains. Full findings:
`reports/reviews/RV-046.md`.

**T-018 review note (RV-047, 2026-12-14):** FAIL with 1 should-fix. Independently verified in the
container: mounted suite 336 passed + 1 skipped; Ruff/mypy clean (58 files); structure verifier exit 0.
The assembly control is strong: untrusted content appears only in per-assembly token-delimited DATA
blocks in the user role, all framing-like sequences (`<<<`, `>>>`, exact markers, the token) are
irreversibly neutralized, the rule line follows every block, the schema is a single canonicalized
inert block that content cannot duplicate, the budget rejects over-limit input with counts only, and
the corpus evaluation reports `instruction_isolation_rate=1.0` (n=4) with
`delimiter_neutralization_rate=1.0` (n=4). No model is called. **RV47-SF-001** (SHOULD FIX): the
registry's `_BY_ID` collapses entries by ID, so with a second version of a prompt `get(id, oldVersion)`
would fail - the versioned lookup required by §4.1 is not actually supportable. Two suggestions: the
developer message is not byte-identical to the registry (schema substitution), and runtime invariants
check marker counts but not per-field content confinement. T-018 is not verified. Full findings:
`reports/reviews/RV-047.md`.

**T-018A review note (RV-048, 2026-12-14):** FAIL with 1 should-fix. RV47-SF-001 (multi-version
registry), RV47-SUG-001 (byte-identical developer instruction; schema moved to the user message with
v1.1.0) and RV47-SUG-002 (confinement invariant + tampered-block test) are independently confirmed
fixed: `get(id)` returns 1.1.0, `get(id,"1.0.0")` returns 1.0.0, numeric ordering gives 1.10.0 >
1.9.0, duplicate `(id,version)` is rejected, system/developer messages are exactly the registry bytes,
and the corpus rates remain 1.000 (n=4). Prompt test modules 26 passed; full mounted suite 342 passed
+ 1 skipped; Ruff/mypy clean (59 files); structure verifier exit 0. **RV48-SF-001** (SHOULD FIX): the
archived v1.0.0 entry was rewritten while keeping version 1.0.0 - its developer text and user
template differ from the released v1.0.0 (`git show b62651a:services/ai/src/prompts/base.py`), and its
lock hash changed from `5b700e02...` to `a188ac63...`. An immutable released version must stay
byte-identical or be superseded by a new version; restore the released content and pin the
historical hash in a test. T-018 remains BLOCKED. Full findings: `reports/reviews/RV-048.md`.

**T-018 final re-review note (RV-049, 2026-12-14):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV48-SF-001 is independently confirmed fixed: the archived v1.0.0 entry matches the released strings
(developer and user template), `content_hash` is again `5b700e02...`, v1.1.0 remains `ee176090...`,
and `verify_lock()` passes. `get(id)` returns 1.1.0, `get(id, "1.0.0")` returns the released entry,
an unknown version is a typed error, and `assemble(version="1.0.0")` raises
`PromptVersionNotRenderableError` carrying only the ID and version (no template content); default
assembly uses 1.1.0. Prompt test modules 28 passed with corpus rates 1.000 (n=4); full mounted suite
344 passed + 1 skipped; Ruff/mypy clean (59 files); structure verifier exit 0. All RV-047 and RV-048
findings are resolved. Full findings: `reports/reviews/RV-049.md`.

**T-012 review note (RV-050, 2026-12-15):** PASS with 4 non-blocking suggestions
(RV50-SUG-001-004; 0 blockers, 0 should-fix). Independently verified: web 107 tests, lint, typecheck,
build (no secrets); AI mounted suite 353 passed + 1 skipped; Ruff/mypy clean (64 files); structure
verifier exit 0; Mode A stack healthy (web 200, restart counts 0) with allowlisted single-line JSON
application logs and no secret/path/traceback/body, uvicorn access logs suppressed. The allowlist is
structural on both sides (unknown keys dropped and counted, invalid values "invalid"), DEBUG cannot
widen it, metrics use fixed names/label enums in-process only, error payloads are code+requestId, and
request IDs are validated/replaced. Suggestions: no `http.request` event on an unhandled 500
(control-verified), the AI route metric label is always "other", incomplete AI errorCode mapping, and
the correlation test rebuilds the web event with the AI logger. PS7/Node22 debt remains. Full
findings: `reports/reviews/RV-050.md`.

**T-013C review note (RV-051, 2026-12-15):** FAIL with 2 should-fix. Independently verified in the
container: evals suite 124 passed; full suite 366 passed; Ruff/mypy clean (63 files); dataset validator
`VALIDATION OK`; e2e CLI exit 0 with 5/5 cases, `mode=mock`, `evidenceClass=harness`,
`notRun=real_model_e2e`, `model=null`, dataset block with sha256, 2 prompt entries, Wilson aggregates
with n=5, and no payload leak; structure verifier exit 0. The raw-input schema rejects
preprocessed/non-synthetic/extra fields, the registry is typed, the runner contains failures with
code-only reasons, scoring reuses the existing Wilson/claim metrics, and the report rejects
real-mode identity gaps. **RV51-SF-001**: an invalid scenario file is uncaught - the CLI exits 1 with
a Pydantic traceback that echoes the rejected input value to stderr (probe:
`input_value='CANARY_REAL_RESUME_VALUE not synthetic'`), instead of a value-free exit 2.
**RV51-SF-002**: required test cases are missing (duplicate IDs, cross-scenario containment,
negative unsupported-claims scoring, registry unknown-tool), though my probes confirm all four
behaviours pass. Two suggestions: looseness of the inner report schema, and `ToolRun.mode` typing
plus registry lookup outside the runner guard. Real-model E2E is NOT RUN. Full findings:
`reports/reviews/RV-051.md`.

**T-013C1 review note (RV-052, 2026-12-15):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV51-SF-001/002 and RV51-SUG-001/002 are independently confirmed resolved. Re-ran: evals suite 132
passed; full suite 366 passed; Ruff/mypy clean (63 files); dataset validator `VALIDATION OK`; e2e CLI
exit 0 with 5/5 cases, `mode=mock`, `evidenceClass=harness`, `notRun=real_model_e2e`, `model=null`;
structure verifier exit 0. Reviewer probes: non-synthetic scenario -> exit 2 with stderr exactly
`E_INVALID_SCENARIO_CORPUS` and no canary/`input_value`/traceback/path; BOM and truncated JSON ->
exit 2 with no leak; duplicate IDs -> exit 2 with `E_DUPLICATE_SCENARIO_ID` and no payload; valid
report accepted while missing identity, missing prompt entries, malformed totals, and malformed case
are rejected; `ToolRun(mode="bogus")` -> `ValueError`; independent corpus hash `8a354d28...`
unchanged. T-013C is ready for the Manager's final status. Real-model E2E remains NOT RUN. Full
findings: `reports/reviews/RV-052.md`.

**T-006 review note (RV-053, 2026-12-15):** FAIL with 1 should-fix (+1 suggestion). Independently
verified: `scripts/ci/tests.ps1` 34/34; `scripts/ci.ps1 -Offline -Json` exit 0 with every executed
step pass and audit/image `not_run(offline)` (no timestamps); the `-Only` offline subset exits 0;
`-Only nope` exits 2 with `E_INVALID_ARGS`; contract drift check reports no drift; the pipeline
re-ran structure, contracts, web lint/typecheck/test/build, AI service + evals suites, the three
evaluation CLIs, secret scan, and lockfile check successfully. The secret scan reports
`path:line:patternName` only (independent seeded-key probe: finding reported, value absent); the
audit/image gates fail closed on missing/malformed reports; the workflow is least-privilege today,
secret-free, and every `uses:` ref matches `actions.lock.json`. **RV53-SF-001** (SHOULD FIX): the
workflow lint does not enforce "permissions grant no more than contents: read" - a copy with
`id-token: write` passes (`MUTATED_PERMISSIONS_PASS=True`). SUGGESTION: the standalone helper CLIs
derive paths incorrectly (`lockfile-check` -> `E_LOCK_MISSING_FILE`, `workflow-lint` ->
`E_WORKFLOW_MISSING`), though their functions work from `ci.ps1`/`tests.ps1`. Hosted run, YAML parse,
and live scanners remain NOT RUN (T-006A). Full findings: `reports/reviews/RV-053.md`.

**T-0061 review note (RV-054, 2026-12-15):** FAIL with 1 should-fix. RV53-SF-001 is independently
confirmed fixed: the permissions parser now requires exactly `contents: read` at top level, job
level, and inline - my probes show `id-token/issues/deployments: write`, `read-all`, `write-all`,
`{}`, an extra read scope, a job-level write, and an inline write all fail with
`E_WORKFLOW_PERMISSIONS`, while the current workflow and an inline `{contents: read}` pass.
`tests.ps1` is 49/49; the full offline pipeline exits 0 with all seven deterministic steps pass and
audit/image `not_run(offline)`; the `-Only` subset exits 0; `workflow-lint.ps1` and
`lockfile-check.ps1` run standalone from another directory with `OK`; absolute explicit secret paths
are scanned value-free. **RV54-SF-001**: standalone `secret-scan.ps1` still exits 1 on the clean tree
with false positives (`ci/tests.ps1:47:aws_access_key`, ...) because its standalone root remains
`scripts`, so repo-relative allowlist keys do not match - the fix prompt requires each helper to exit
0 standalone. Hosted run and YAML parse remain NOT RUN (T-006A). Full findings:
`reports/reviews/RV-054.md`.

**T-0061A final re-review note (RV-055, 2026-12-15):** PASS (0 blockers, 0 should-fix,
0 suggestions). RV54-SF-001 is independently confirmed fixed: standalone `secret-scan.ps1` prints
`OK` and exits 0 both from the repository root and from `$env:TEMP` using the absolute script path,
because the default root is now the repository root and the standalone entry passes it explicitly.
The exact repo-relative allowlist is unchanged (diff is root derivation + `OK` output only), and
seeded fake credentials in absolute and relative explicit paths still produce
`path:line:patternName` findings with exit 1 and no value. `tests.ps1` grew 49 → 54 (54/54 pass);
the full offline pipeline exits 0 with all seven deterministic steps pass and audit/image
`not_run(offline)`; the `-Only` subset exits 0; workflow lint and lockfile check run standalone with
`OK`; `Contracts are up to date.` and `STRUCTURE OK`. All RV-053/RV-054 findings are resolved.
Hosted run and YAML parse remain NOT RUN (T-006A). Full findings: `reports/reviews/RV-055.md`.

**T-040 review note (RV-056, 2026-12-15):** PASS with 1 non-blocking suggestion
(RV56-SUG-001; 0 blockers, 0 should-fix). Independently verified: encryption typecheck exit 0 and
36 tests pass; web 107 tests, lint, typecheck, build exit 0; contracts up to date; structure verifier
exit 0; CI tests 54/54; CI offline subset exit 0. The vault format v1 (Argon2id KEK, AES-256-GCM
wrapped vault key with canonical NUL-joined header AAD, per-record HKDF, record AAD, random 12-byte
nonces) is implemented with strict import validation (19 MiB min memory, 1 GiB/100 max, p=1,
hash 32), value-free error codes, KEK zeroization, and best-effort lock. `hash-wasm@4.13.0` (MIT,
exact, locally bundled WASM, no install scripts, no transitive deps) is the only runtime dependency;
the lockfile adds only it plus peer-suffix key normalization. I independently reproduced the
Argon2id constant with Node `crypto.argon2Sync`, showed hash-wasm equals Node's native Argon2id, and
confirmed the RFC 5869 HKDF and NIST AES-GCM constants. The boundary scanner (with a seeded negative
fixture) and the static no-network/no-storage/no-logging scan pass. Browser Worker execution and
browser timing are NOT RUN; the measured KDF median (~196 ms) is below the 500-1000 ms target and is
flagged for calibration rather than silently changed. Suggestion: `createVault` does not validate
caller-supplied KDF parameters before deriving (a weak-parameter header becomes unusable on unlock);
validate unless an explicit test-only path is documented. Node 22/PS7 debt remains. Full findings:
`reports/reviews/RV-056.md`.

**Manager acceptance (2026-12-15, after RV-055 PASS):** T-006, T-0061, and T-0061A are `VERIFIED`.
Manager final gate rerun independently on the committed tree at HEAD `e34052c`: `scripts/ci/tests.ps1`
**TOTAL=54 PASSED=54 FAILED=0**, exit 0; standalone `secret-scan.ps1`, `workflow-lint.ps1`, and
`lockfile-check.ps1` each print `OK` and exit 0, including `secret-scan.ps1` run from `$env:TEMP` against
its absolute path; my own seeded synthetic AWS key in an absolute path and in a relative explicit path
returns exit 1 with `path:line:patternName` only and the value absent; `Test-WorkflowLint` passes the
current workflow, fails a copy with `id-token: write` added (`E_WORKFLOW_PERMISSIONS`), and passes inline
`{contents: read}`; full `scripts/ci.ps1 -Offline -Json` exits 0 in one run with
`structure/contracts/web/ai/evals/secrets/lockfile=pass`, `audit/image=not_run (offline)`, `ok=true`;
`-Only nope` exits 2; the `-Only` offline subset exits 0; `scripts/generate-contracts.ps1 -Check` reports
`Contracts are up to date.`; `pnpm run verify:structure` reports `STRUCTURE OK`; `git status --short` is
clean. The `e34052c` diff is root derivation plus `OK` output in `secret-scan.ps1`, five regression cases in
`tests.ps1`, and reports; the allowlist is unchanged and patterns were not widened. `RV53-SF-001`,
`RV53-SUG-001`, and `RV54-SF-001` are all closed. Hosted CI, live pnpm/pip/Trivy scans, and a real YAML
parse remain `NOT RUN` and are owned by `T-006A`; Node 22 / PowerShell 7 remain unverified debt.

**Manager decision (2026-12-15, after T-006 gate):** T-040 (Vault crypto core) is activated `READY` with
`prompts/task-040.md`. Both its dependencies (T-002, T-006) are `VERIFIED`, and the owner's D-010 decision
(2026-12-13) already approves the vault architecture with the KDF parameters and library validated at
implementation and no passphrase recovery in the MVP, so OQ-005/OQ-019 do not block it. The prompt requires
the coder to select an audited Argon2id WASM library (exact-pinned; registry access authorized only to
`https://registry.npmjs.org` for that install; no PBKDF2 fallback or custom crypto), implement the
`PRIVACY.md` §5.3 v1 header/record formats and AAD rules, add published known-answer vectors, tamper and
weak-parameter tests, the client-only boundary test, value-free/no-network static checks, and a measured
KDF benchmark; the independent review must include a security review of the crypto composition and library
choice. No auth, session, IP-bucket, or Phase 2/3 decision is bypassed: T-010 remains `BLOCKED` on OQ-021.

**T-040 review note (RV-056, 2026-12-15):** PASS with one non-blocking suggestion. The reviewer independently
reproduced the Argon2id, HKDF-SHA-256, and AES-256-GCM known-answer constants (including a cross-check of
`hash-wasm` against Node `crypto.argon2Sync`), the lifecycle rewrap, the tamper matrix, weak-parameter
rejection, the boundary negative fixture, and the static no-network/no-storage/no-logging scans;
encryption typecheck exit 0 and 36 tests; web 107 tests/lint/typecheck/build; contracts/structure green.
`RV56-SUG-001`: `createVault` accepts arbitrary `KdfParameters` and derives before any bounds check, so a
caller can create a header that `validateHeader` later rejects as `E_VAULT_WEAK_KDF`. Full findings:
`reports/reviews/RV-056.md`.

**Manager gate decision (2026-12-15, after RV-056 PASS):** T-040 is `BLOCKED`, not `VERIFIED`, and
correction task T-0401 is `READY` with `prompts/fix-T-040-01.md`. The post-commit gate on HEAD `b44f3a9`
found a mandatory failure the pre-commit review could not see: `scripts/ci/tests.ps1` is **51/54** with
three secret-scan failures, the standalone scan exits 1 on
`packages/encryption/src/kdf.ts:30:generic_assignment`, and the offline subset exits 1 with
`secrets=fail E_SECRETS_FOUND`. Reproduced by me directly (`git status --short` clean; scan output is
value-free). Root cause: a local variable named `password` was assigned the 16-character identifier
`encodePassphrase`, which matches the generic assignment heuristic; the scan covers `git ls-files` only,
and the new package files were untracked when the coder and reviewer ran 54/54. The fix must not weaken detection: no allowlist entry for `packages/encryption/src`, no
pattern change. `RV56-SUG-001` is carried into T-0401 as required scope, and the tracked-files blind spot
is recorded as review debt with the post-commit gate as the control. All other gate items were green:
encryption 36 tests, web 107 tests/lint/typecheck/build, contracts up to date, `STRUCTURE OK`, and a
lockfile delta limited to `hash-wasm@4.13.0`, the new importer, and pnpm peer-suffix normalization with no
version changes.

**T-0401 review note (RV-057, 2026-12-15):** FAIL, but both Coder-attributable corrections are independently
verified: `kdf.ts` renames the false-positive-shaped local with unchanged UTF-8/zeroization behaviour,
`createVault` now validates KDF parameters before randomness/derivation via helpers shared with
`validateHeader`, and the derive-spy test rejects 14 invalid sets with zero derivations; encryption 53
tests pass, web 107 tests/lint/typecheck/build, contracts, and structure are green. **RV57-BLK-001**
(task-level, Manager action): the uncommitted planning-document edits quoted the pre-fix literal, so the
tree scan failed on `NOTES.md:2026` and `REVIEW.md:996`. **RV57-SUG-001**: `createVault` spreads
`algorithm: "argon2id"` into the strength check, so a caller-supplied extra `algorithm` field is
normalized rather than rejected as an extra field. Full findings: `reports/reviews/RV-057.md`.

**Manager resolution (2026-12-15, after RV-057 FAIL):** I reworded both planning-document lines (no scanner
change, no allowlist); the tracked tree now scans `OK`, `scripts/ci/tests.ps1` is **54/54**, and the offline
subset exits 0 with `secrets=pass`; encryption typecheck exit 0 and 53 tests. I then scanned the prospective
commit explicitly, including every untracked deliverable: the only remaining match is
`reports/implementation/T-0401.md:10` (**MG-057-001**) — the Coder-owned report quotes the pre-fix literal
and would fail the committed-tree scan. I do not edit implementation reports, so T-0401 stays `BLOCKED`
and T-0401A is `READY` with `prompts/fix-T-0401-01.md`: reword that one line, mark the report
`IMPLEMENTED`, and record the final gate evidence; no code change authorized. `RV57-SUG-001` is carried
into T-041 as required scope, not deferred. This also confirms the review's task-level finding was correct
and that the post-commit gate is doing its job.

**Manager decision (2026-12-15, after RV-054 FAIL):** T-0061 is `BLOCKED` and correction task T-0061A is
`READY` with `prompts/fix-T-0061-01.md`. I reproduced `RV54-SF-001` myself on the reviewed tree: running
the absolute `scripts/ci/secret-scan.ps1` from `$env:TEMP` exits 1 and reports `ci/tests.ps1:47:aws_access_key`,
`:48:github_token`, and `:50:private_key`, which means the default root is still `scripts` and the
repository-relative allowlist never matches. The permissions-lint correction is genuinely fixed
(`RV53-SF-001` closed), `workflow-lint.ps1`/`lockfile-check.ps1` standalone are fixed (`RV53-SUG-001`
closed for those two), tests are 49/49, and the offline pipeline is green, so the remaining fix is narrow
and confined to one file plus its regression tests. I explicitly forbid "fixing" this by adding
`ci/tests.ps1|…` allowlist entries or widening the patterns; the allowlist must stay repo-relative and
exact. No `VERIFIED` gate is run for T-006 or T-0061. Hosted execution and the real YAML parse remain
`NOT RUN` (T-006A).

**Manager note (2026-12-15):** the T-0061 correction was committed by the repository owner as `7414b68`
(`feat: enforce least privilege in CI workflow permissions and improve standalone helper usability`); the
committed diff is confined to `scripts/ci/{workflow-lint,lockfile-check,secret-scan,tests}.ps1` plus the
reports, and `package.json`, `ci.ps1`, lockfiles, the workflow, and application code are untouched. My
reproduction above was run on that committed tree.

**Manager decision (2026-12-15, after RV-053 FAIL):** T-006 is `BLOCKED` and correction task T-0061 is
`READY` with `prompts/fix-T-006-01.md`. I reproduced both findings on the committed tree at HEAD
`8b6efff`: the current workflow passes the lint, and a copy with `id-token: write` added under
`permissions` also passes (`Pass=True`), so the least-privilege rule is not enforced; both standalone
helpers exit 1 with `E_WORKFLOW_MISSING` / `E_LOCK_MISSING_FILE`. No `VERIFIED` gate is run for T-006.
`RV53-SUG-001` is in the same files and is carried as **required** T-0061 scope. The reviewer's other
evidence stays green (offline tests 34/34, pipeline exit 0, contract check clean, `STRUCTURE OK`), so the
fix is narrow: a real permissions parser, correct standalone roots, and the matching fixtures. The
workflow itself is already least-privilege and must not be weakened. Hosted execution and the real YAML
parse remain `NOT RUN` (T-006A); no scan is reported as executed.

**Manager note (2026-12-15):** the two T-006 commits (`8aec559`, `8b6efff`) are authored by the repository
owner, not by an AI session; the reviewed files are exactly the CI scripts, workflow, the one-line
`package.json` script, and the reports. No application or lockfile change was committed.

**Manager acceptance (2026-12-15, after RV-050):** T-012 is `VERIFIED`. Manager final gate rerun
independently on the clean tree at HEAD `39bfaf2`: web 16 files / 107 tests, lint/typecheck/build exit 0
with no `APPLYSMART*` variables; AI suite 353 passed + 1 skipped; Ruff/mypy exit 0 (64 files);
`STRUCTURE OK`. Live Mode A: all three services healthy, restart counts 0, `/health` 200, and the last
application events are `{"durationMs":…,"event":"http.request","level":"INFO","requestId":"req_…",
"service":"ai","status":"2xx","ts":…}` — allowlisted keys only, with no request path, uvicorn access
line, body, password, or traceback. The four suggestions are non-blocking and are carried as **required**
T-024 scope rather than dropped: 5xx must also emit one `http.request` event, the route label must be
classified from known prefixes, 400/405/422 must map to their documented codes, and the correlation test
must use the real web logger.

**Manager decision (2026-12-15, after RV-050):** T-013C is activated `READY` with
`prompts/task-013C.md`. It is the last evaluation-layer prerequisite for T-030 and is executable without a
model: the harness, schema, scoring, and report are proven by deterministic meta-tests, and the real-model
block stays `NOT RUN` with no accuracy claim. T-006 remains `TODO`; T-010 stays `BLOCKED` on OQ-021.

**Manager decision (2026-12-15, after RV-051 FAIL):** T-013C is `BLOCKED` and correction task T-013C1 is
`READY` with `prompts/fix-T-013C-01.md`. I reproduced RV51-SF-001 myself on the clean tree at HEAD
`1fc4acd` (synthetic canary, repository mounted read-only): exit 1, traceback present, and
`input_value='CANARY_REAL_RESUME_VALUE not synthetic'` echoed to stderr — a real leak path and a breach
of the documented invalid-corpus exit 2. No `VERIFIED` gate is run for T-013C. RV51-SUG-001/002 are in the
same files, so they are carried as **required** T-013C1 scope rather than deferred. The reviewer's other
evidence stays green (evals 124, full 366, Ruff/mypy, validator, CLI 5/5, `STRUCTURE OK`), so the fix is
narrow: parsing-error confinement, four missing tests, and schema/mode tightening. T-006 remains `TODO`;
T-010 stays `BLOCKED` on OQ-021.

**Manager acceptance (2026-12-15, after RV-052):** T-013C and T-013C1 are `VERIFIED`. Manager final gate
rerun independently on the tree at HEAD `1fc4acd` plus the reviewed T-013C1 changes: evals suite **132
passed**; full mounted suite **366 passed**; Ruff/mypy exit 0 (63 files); dataset validator `VALIDATION
OK`; e2e CLI exit 0 with `cases=5 passed=5 failed=0`, `mode=mock`, `evidenceClass=harness`,
`notRun=["real_model_e2e"]`; contract check `Contracts are up to date.`; `STRUCTURE OK`. My own probe
suite (23/23) confirmed: invalid corpus exits 2 with `E_INVALID_SCENARIO_CORPUS` and no canary,
`input_value`, traceback, or path; BOM and truncated JSON exit 2 with no leak; duplicate IDs exit 2 with
`E_DUPLICATE_SCENARIO_ID`; report validation rejects a missing `dataset.sha256`, missing
`promptRegistry.entries`, non-integer totals, and a case missing `latencyMs`; `ToolRun(mode="bogus")`
raises; `get("no_such_tool")` raises `UnknownToolError`; raising-then-good adapters yield
`failed,passed` with `E_ADAPTER_ERROR` only; and the corpus SHA-256 is unchanged at
`8a354d2824918b480b26c009b93f5593fa84fa54b8759d2d9f925ec969096ef6`. Real-model E2E stays `NOT RUN`
(T-017/T-046); no accuracy is claimed.

**Manager decision (2026-12-15, after RV-052):** T-006 is activated `READY` with `prompts/task-006.md`.
It is the only executable task remaining: every Phase 2/3 task is gated by T-010/OQ-021. Because no Git
remote exists (D-023 owner action) and no network access is authorized, hosted-runner execution and a
real YAML parse cannot be verified now, so the Manager splits the task: **T-006** delivers and verifies
the provider-neutral pipeline, scan gates, lockfile check, secret scan, workflow definition, and
structural lint locally/offline; **T-006A** (hosted activation) is `BLOCKED` until the owner configures
the remote. OQ-013 remains open with the owner, but the workflow follows the D-023 private-GitHub
decision and the pipeline script is provider-neutral, so a provider change would replace only the YAML
wrapper. No gate or threshold is weakened; SHA/digest pinning is explicitly deferred to T-006A because
the host cannot resolve them offline.

**Manager acceptance (2026-12-14, after RV-049):** T-018, T-018A, and T-018B are `VERIFIED`. Manager
final gate rerun independently on the clean tree at HEAD `00fb8ed`: prompt modules 28 passed; full AI
suite 344 passed + 1 skipped; Ruff/mypy exit 0 (59 files); `STRUCTURE OK`. My own probe confirmed
`V1_HASH=5b700e02…a96`, `LOCK_OK=True` with `1.0.0/5b700e02` and `1.1.0/ee176090`, `LATEST=1.1.0`,
`UNKNOWN_VERSION_TYPED`, the guard raising with id+version only and no content/template leakage, and
default assembly `1.1.0` with `system/developer/user` roles, schema before data, untrusted content only
in the user message, and three rule lines. No model was called and no model-injection claim is made.

**Manager decision (2026-12-14, after RV-049):** T-012 is activated `READY` with
`prompts/task-012.md`. It is the NFR-PRIV-008 gate (allowlisted logging, content-free metrics, request-ID
correlation) that must land before AI workflows handle user data, and its dependencies (T-009, T-011)
are `VERIFIED`. T-013C remains `TODO`; T-010 stays `BLOCKED` on OQ-021.

**Manager verification (2026-12-14, after RV-048):** Confirmed independently: `git show
b62651a:services/ai/src/prompts/base.py` has the developer text `"Use the JSON schema below … Omit
unsupported claims rather than guessing.\n{{SCHEMA_BLOCK}}"` and a user template without
`{{SCHEMA_BLOCK}}`, while `base_v1.py` has a shortened developer text and a user template containing
`{{SCHEMA_BLOCK}}`; the released lock recorded `5b700e02…a96` for v1.0.0 and the current lock records
`a188ac63…d495`. Baseline gate on the current tree: prompt modules 26 passed; full AI suite 342 passed +
1 skipped; Ruff/mypy exit 0 (59 files); `STRUCTURE OK`.

**Manager decision (2026-12-14, after RV-048):** T-018B created (`prompts/fix-T-018-02.md`). Required:
restore the released v1.0.0 byte-for-byte, regenerate the lock to the released hash, pin the released
strings and hash in a test, and add an explicit renderability guard so a version that cannot satisfy the
current rendering contract fails closed with a typed value-free error instead of a generic integrity
failure. v1.1.0 content and the assembly contract are unchanged. T-018A and T-018 stay `BLOCKED` until
T-018B is implemented and re-reviewed.

**Manager decision (2026-12-14, after RV-047):** T-018A created (`prompts/fix-T-018-01.md`) covering all
three findings. `RV47-SF-001` is required because versioned lookup is the registry's core contract and
T-026/T-030 will record prompt versions. Both suggestions are required: `RV47-SUG-001` because an
instruction message that is not byte-identical to its versioned value undermines the hash guarantee, and
`RV47-SUG-002` because confinement is the property the control claims to prove. The fix moves the schema
block into the user message (template bumped to 1.1.0 with a regenerated lock) rather than weakening the
invariant, and adds a tamper test that must fire. T-018 stays `BLOCKED` until T-018A is implemented and
T-018 is re-reviewed.

**Manager verification (2026-12-14, after RV-047):** Confirmed the finding by inspection of
`services/ai/src/prompts/registry.py:16-31` (`_BY_ID` collapses by ID) and `base.py:15-19`
(`{{SCHEMA_BLOCK}}` inside the developer template). Baseline gate on the current tree: AI suite 336
passed + 1 skipped; Ruff/mypy exit 0 (58 files); `STRUCTURE OK`.

**Manager acceptance (2026-12-14, after RV-046):** T-014A is `VERIFIED`. Manager final gate rerun
independently on the current tree: Mode A `docker compose config` → `redis,ai,web`, one published
`3000`, no `host-inference`, `backend`/`inference` internal; Mode B two-file config → `ai` networks
exactly `backend,host-inference,inference` with `extra_hosts`, `web` (`backend,edge`) and `redis`
(`backend`) excluded, zero volumes, no inference container, `host-inference` not internal; Mode B +
`--profile ollama` validates. A host-gateway container probe reached the native engine
(`/api/version` 200, `MODEL_COUNT=3`) with no pull. Settings probes: native URL accepted; foreign host,
userinfo, and query rejected naming only the variable with no URL echo; `output>context` rejected naming
`APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS`. AI suite 316 passed + 1 skipped; Ruff/mypy exit 0 (51
files); web 97 tests, lint/typecheck/build exit 0; `STRUCTURE OK`. `RV46-SUG-001` is carried as
**required** scope in T-024 (attach `worker` to the bridge and make the dev-script cleanup include the
override, verified by a post-down network check).

**Manager decision (2026-12-14, after RV-046):** T-018 is activated `READY` with the already-prepared
`prompts/task-018.md`; it is the prompt-injection control on the path to T-026 and its dependencies
(T-013D, T-014, T-016) are `VERIFIED`. T-012 and T-013C remain `TODO` (structurally unblocked, not
selected), and T-010 stays `BLOCKED` on OQ-021.

**Manager acceptance (2026-12-14, after RV-045):** T-011 is `VERIFIED`. Manager final gate rerun
independently on the clean tree at HEAD `920ddcf`: mounted AI suite 285 passed + 1 skipped; Ruff/mypy
exit 0 (51 files); dataset validator `VALIDATION OK`; web 15 files / 97 tests, lint/typecheck/build exit
0; `STRUCTURE OK`. RV-043's findings were closed by T-011A (RV-044, `VERIFIED`) and re-verified here, so
all 11 T-011 acceptance criteria have independent PASS evidence.

**Manager decision (2026-12-14) — native Windows Ollama:** The owner runs Ollama natively on Windows and
manages models there, so duplicating it in Docker is rejected. D-009 and D-016 are amended and D-040 is
accepted: Mode A (mock, default, topology unchanged), Mode B (native Ollama via an additive Compose
override and a dedicated non-internal `host-inference` bridge attached only to `ai`/worker), Mode C
(containerized inference, optional/future). Architecture, EVALS, PRIVACY, THREAT_MODEL (TM-048), README,
`.env.example`, and the runbook are updated as Manager-owned planning changes. **T-005 and T-014 remain
`VERIFIED`**: Mode A behaviour and the base Compose file are preserved, and the provider change is
additive and reviewed under T-014A; no regression is identified. T-014A is created `READY` with
`prompts/task-014A.md`.

**Manager acceptance (2026-12-14, after RV-044):** T-011A is `VERIFIED`. Manager final gate rerun
independently on the current tree: mounted AI suite 285 passed + 1 skipped; `test_storage.py` 53
passed; Ruff/mypy exit 0 (51 files); web 15 files / 97 tests, lint/typecheck/build exit 0; `STRUCTURE
OK`. I also re-ran the probes myself: exhausted scan → `complete=False` with the matching key retained
for TTL; drained scan → `complete=True` with the key gone; key-budget truncation → `complete=False`
(deleted 2, incomplete); fresh 1800 s input preserved by the sweeper while a 30 s input is deleted;
`ttl=0`/`-1` raise `InvalidTTLError` while a valid TTL against an unreachable Redis raises
`StorageUnavailableError`. **T-011 itself remains `BLOCKED`** pending its own final re-review; RV-044
explicitly scoped its verdict to the fix.

**Manager decision (2026-12-14, before T-010):** T-010 is moved from `TODO` to `BLOCKED`. Its own
requirements include `OQ-021` ("are hashed IP buckets acceptable?"), which is still open with
owner/legal. Implementing a hashed-IP bucket, or dropping it while `NFR-SEC-004` is a MUST, would decide
a privacy question without the owner. T-010 becomes `READY` once OQ-021 is answered; the session and
global quota parts cannot be split out without an owner-approved board change.

**Manager decision (2026-12-14, after RV-043):** T-011A created (`prompts/fix-T-011-01.md`) covering all
three findings. The completeness flag is a privacy guarantee (NFR-PRIV-006/007), so `RV43-SF-001` is
required, not optional; `RV43-SUG-001` is required because misclassifying a caller error as a storage
outage changes retry behaviour; `RV43-SUG-002` is required because the sweeper primitive would otherwise
be unsafe for any concurrent worker. Fix design is specified: a scan result carrying `exhausted`,
completeness derived only from that flag, TTL validation before the driver handler, and an explicit
60-second input grace rule with fail-safe behaviour when the TTL is unreadable. T-011 stays `BLOCKED`
until T-011A is implemented and T-011 is re-reviewed.

**Manager acceptance (2026-12-14, after RV-042):** T-009 is `VERIFIED`. Manager final gate rerun
independently: the AI image was rebuilt from `services/ai` and `redis.__version__` is `6.4.0`; AI suite
232 passed + 1 skipped both from the image and from the mounted source; Ruff/mypy exit 0 (42 files);
web 15 files / 97 tests, lint/typecheck exit 0; `next build` exit 0 with 0 `APPLYSMART*` variables;
`STRUCTURE OK`. The cross-language vector was recomputed in the container from first principles
(body SHA-256 `2d384245…128a`, signature `7fad30b8…21e0`) and matches both suites. I also read
`security/auth.py` and `server/ai/signer.ts` and confirmed the two suggestions are accurate:
`createInternalHeaders` uses the supplied method verbatim while the verifier uppercases the request
method, and the middleware protects only the `/internal/v1/` prefix, so the exact `/internal/v1` path
falls through. Both are carried as **required** T-024 scope rather than dropped, because T-024 adds the
first real internal routes and the first real caller of the signer.

**Manager decision (2026-12-14, before T-011):** No new dependency is authorized for T-011; it must use
the existing `redis==6.4.0` client in `services/ai`. Key builders must reject malformed job IDs and
bindings so an unvalidated string can never be interpolated into a Redis key.

**Manager acceptance (2026-12-14, after RV-041):** T-008 is `VERIFIED`. Manager final gate rerun
independently on the current tree (clean at HEAD `889e7b7`): web `Test Files 12 passed`, `Tests 84
passed`; `lint` and `typecheck` exit 0; `build` exit 0 with 0 `APPLYSMART*` variables and no listener on
6379; AI suite 210 passed + 1 skipped; Ruff/mypy exit 0 (39 files); `STRUCTURE OK`. I also read the
cookie, origin, service, and store modules: `HttpOnly`/`SameSite=Lax`/`Path=/`/`Max-Age` with `Secure`
only in production and no `Domain`; constant-time HMAC verification before store access; refresh TTL is
`min(idle, remaining absolute)`. `apps/web/package.json` pins `"redis": "6.4.0"` with a Redis-only
lockfile delta. The three suggestions are non-blocking and are **carried as required scope** rather than
dropped: `RV41-SUG-001` into T-024 (purge when the signed cookie is valid but the record is absent),
`RV41-SUG-002` and `RV41-SUG-003` into T-025 (typed storage-outage code; shared origin-enforcing
mutation middleware).

**Manager decision (2026-12-14, before T-009):** Exactly one Redis client (`redis`, redis-py) is
authorized as an exact-pinned direct dependency of `services/ai` for T-009, changing only
`services/ai/pyproject.toml` and `services/ai/uv.lock`. `applysmart-ai:test` must be rebuilt before any
result is reported. The nonce store must be an interface with Redis and deterministic in-memory
implementations; `fakeredis` and other mock libraries are not authorized.

**Manager acceptance (2026-12-14, after RV-040):** T-005 is `VERIFIED`. Manager final gate rerun
independently on the current tree: `docker compose config` -> `redis,ai,web` with exactly one published
port `3000`; mock config -> same three; ollama/vLLM configs exit 0 with no inference in the default
stack; `up -d --build` -> all three healthy; web `/health` 200 and AI `/internal/v1/health` 200; Redis
`id -u` 999 / `id -un` `redis`, authenticated `PONG`, unauthenticated `NOAUTH`, `save` empty,
`appendonly no`, `maxmemory 134217728`; only host port 3000; restart healthy; logs free of the
development password, environment dump, and traceback; teardown clean; web 48 tests,
lint/typecheck/build exit 0; AI suite 210 passed + 1 skipped; Ruff/mypy exit 0; `STRUCTURE OK`.
T-008 was selected as the next task (`prompts/task-008.md`), with exactly one exact-pinned Redis client
authorized for the web app.

**Manager acceptance (2026-12-14, after RV-039):** T-005A is `VERIFIED`. The Manager final gate was
rerun independently on the current tree: plain `docker compose config` -> services `redis,ai,web` with
exactly one published port `3000`; mock config -> the same three; ollama/vLLM configs exit 0 with no
inference service in the default stack; `docker compose up -d --build` brought all three healthy; web
`/health` 200 and AI `/internal/v1/health` 200; Redis `id -u` 999 and `id -un` `redis`; authenticated
`PING` `PONG` and unauthenticated `NOAUTH`; `save` empty, `appendonly no`, `maxmemory` 134217728,
`allkeys-lru`; `/data` and `/tmp` tmpfs on a read-only root; only host port 3000 listening; restart
healthy; logs free of the development password, environment dump, and traceback; teardown complete;
web 48 tests, lint/typecheck/build exit 0; AI suite 210 passed + 1 skipped; Ruff/mypy exit 0;
`STRUCTURE OK`. At that point T-005 itself remained `BLOCKED` because RV-039 explicitly scoped its
verdict to the fix task; RV-040 later supplied the T-005 final re-review and it is now `VERIFIED`.

**Manager decision (2026-12-14, before T-008):** Exactly one Redis client (`redis` or `ioredis`) is
authorized as an exact-pinned direct dependency of `apps/web` for T-008, changing only
`apps/web/package.json` and `pnpm-lock.yaml`. No other dependency may be added, upgraded, or removed.
The client must be constructed lazily so `next build` passes with no Redis and no secret, and an
in-memory store plus injectable clock must keep tests deterministic and offline.

**Manager decision (2026-12-14, after RV-038):** T-005A created (`prompts/fix-T-005-01.md`). Required:
remove the `mock` profile from `web` so the base web/AI/Redis stack starts without a profile while
inference remains profile-selected; set `user: redis` for a verified non-root Redis (uid/gid 999) and
make Redis read-only with a `/data` tmpfs if feasible; correct the README hardening claim; re-run all
T-005 checks. The three suggestions are optional. T-005 stays `BLOCKED` until T-005A is implemented
and T-005 is re-reviewed.

**Manager acceptance (2026-12-14, after RV-035–RV-037):** T-013B, T-013D, T-004, and T-004A are
`VERIFIED`; T-013D1 was already `VERIFIED` via RV-033. Manager final gates were rerun independently:
mounted evals suite 115 passed; workflow CLI `ok=true` 16/16; adversarial CLI `ok=true` 15/15 with all
zero-tolerance counters 0; validator `VALIDATION OK`; web 48 tests, lint/typecheck/build exit 0; AI
suite 210 passed + 1 skipped; Ruff/mypy exit 0; `STRUCTURE OK`. Node 22 and PowerShell 7 remain
**NOT RUN**; they are separately tracked environment debt, not T-004 acceptance criteria, and are not
waived. T-005 was selected as the next task and `prompts/task-005.md` was generated.

**Manager decision (2026-12-14, after RV-032):** T-013D1 created (`prompts/fix-T-013D-01.md`). Required:
at least two cases per attack type including homoglyph; canary IDs resolved to real sentinel values in
memory so leaks are detectable; dataset metadata in the report; documented CLI `PYTHONPATH`. The
zero-tolerance interpretation (missed expected rules and unexpected compliant findings, not deliberate
attack detections) is confirmed. T-013D stays `BLOCKED` until T-013D1 is implemented and re-reviewed.

**Manager decision (2026-12-14, after RV-029):** T-022A created (`prompts/fix-T-022-01.md`) to complete
the original T-022 deliverable and fix the alias matcher. Canonical names are surface forms;
punctuation is normalized consistently (`c#`→`csharp`, `c++`→`cpp`, `.net`→`dotnet`,
`node.js`→`nodejs`); ambiguous short aliases (`js`, `ts`, `py`, `ml`, `go`) are removed; matching is
token-boundary only. T-022 stays `BLOCKED` until T-022A is implemented and T-022 is re-reviewed.

**Manager decision (2026-12-14, after RV-025):** T-019A created (`prompts/fix-T-019-01.md`). Add the
contract README section; compare canonical payloads in dedupe; and require evidence-ID derivation
verification plus uniqueness in a ledger (the suggestion is required because it closes a spoofing
path). T-019 stays `BLOCKED` until T-019A is implemented and T-019 is re-reviewed.

**Manager decision (2026-12-14, after RV-022):** T-015A created (`prompts/fix-T-015-01.md`). The
unsupported claim rate must be added with `n` and a Wilson interval; baseline updates require a
reason; limited runs record both full and evaluated hashes; percentiles use a correct small-sample
method; `accepted` reflects structured validity; a harness-level socket guard is required. T-015
stays `BLOCKED` until T-015A is implemented and T-015 is re-reviewed.

**Manager decision (2026-12-14, after RV-017):** T-013A1 created (`prompts/fix-T-013A-01.md`).
Verifier FP/FN must match `EVALS.md`; proportion metrics carry Wilson intervals and F1/macro/MRR
carry seeded bootstrap intervals; data-undefined inputs return `MetricResult(value=None, reason=...)`;
macro averaging skips absent labels and records the included set; a real mutated fixture is required.
T-013A stays `BLOCKED` until T-013A1 is implemented and T-013A is re-reviewed.

**Manager decision (2026-12-14, after RV-013):** T-007B created (`prompts/fix-T-007-02.md`) to add
the missing Zod version-presence tests, prove them with a temporary negative check, and correct the
contracts README. T-007A is `BLOCKED`; T-007 remains `BLOCKED` until T-007B is implemented and
re-reviewed.

**Manager decision (2026-12-13, after RV-012):** T-007A created (`prompts/fix-T-007-01.md`).
`ErrorResponse` will carry `schemaVersion` (rule: top-level response envelopes only); the `$ref`
inliner is approved retroactively on condition of unit tests for nested/recursive/conflicting refs;
the fixtures location in the AI test tree is formally accepted; Python attributes standardize on
snake_case with camelCase wire aliases. T-007 stays `BLOCKED` until T-007A is implemented and T-007 is
re-reviewed.

**Manager decision (2026-12-13):** T-004A created (`prompts/fix-T-004-01.md`). `zod` is authorized as
an exact-pinned direct dependency of `apps/web`; unknown `APPLYSMART_AI_*` variables must be rejected;
`.env.example` names are canonical (`APPLYSMART_<NAME>` shared/web-owned, `APPLYSMART_AI_<NAME>`
AI-only, `APPLYSMART_WEB_<NAME>` reserved for a future collision); URL userinfo must never be logged.
T-004 stays `BLOCKED` until T-004A is implemented and T-004 is re-reviewed.

**Manager decision (2026-12-13, after RV-009):** T-004B created (`prompts/fix-T-004-02.md`) to enforce
the documented 32-character secret minimum and Redis URL scheme on the web side, and to make the
instrumentation fail fast at runtime after a value-free log (RV9-SUG-001 included because fail-fast is
an explicit T-004 objective). T-004A is `BLOCKED`; T-004 remains `BLOCKED` until T-004B is implemented
and T-004 is re-reviewed.

**T-0401 review note (RV-057, 2026-12-15):** FAIL, but no coder-attributable should-fix remains.
Both in-scope corrections are independently confirmed: `kdf.ts` renames the false-positive-shaped
local (no allowlist or regex change) and `createVault` now validates KDF strength via a helper shared
with `validateHeader` before randomness/derivation (derive spy: 14 rejected sets, zero calls).
Encryption typecheck exit 0 and 53 tests pass; an explicit scan of every package `.ts` file reports
no package findings. **RV57-BLK-001** (task-level, Manager action): `NOTES.md:2026` and
`REVIEW.md:996` quote the pre-fix literal, so `secret-scan.ps1` exits 1 with only those two
`generic_assignment` findings, `tests.ps1` is 51/54, and the offline subset fails with
`secrets=E_SECRETS_FOUND`. The scanner must not be weakened and the coder may not edit planning
documents. A suggestion remains: `createVault` injects `algorithm: "argon2id"` before validation, so
a caller-supplied extra `algorithm` is normalized rather than rejected.

**T-0401A review note (RV-058, 2026-12-15):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV57-BLK-001 and MG-057-001 are resolved: the Manager reworded the planning-document lines, and the
T-0401 report no longer reproduces a scanner-shaped assignment. Independently verified:
tracked-tree secret scan `OK` exit 0; explicit scan of the report plus every package `.ts` file `OK`
exit 0 with no findings; `tests.ps1` 54/54; offline subset exit 0 with all five steps pass
(`secrets=pass`); encryption typecheck exit 0 and 53 tests; web 107 tests; contracts up to date;
`STRUCTURE OK`. Only `reports/implementation/T-0401.md` changed in this correction; no allowlist or
pattern change. RV57-SUG-001 is carried into T-041 by decision. Browser Worker/timing remain NOT RUN.
Full findings: `reports/reviews/RV-058.md`.

**Manager final gate (2026-12-15, after RV-058 PASS, HEAD `f79afe4`, clean tree):** independently re-ran the
full documented gate: encryption typecheck exit 0 and **53 tests**; tracked-tree `secret-scan.ps1` `OK` exit 0;
explicit-path scan of `reports/implementation/T-0401.md` + `reports/reviews/RV-058.md` + every
`packages/encryption/{src,tests}/**/*.ts` `OK` exit 0 with no findings; standalone temp-directory scan `OK`
exit 0; `scripts/ci/tests.ps1` **54/54**; `ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline`
exit 0 with all five steps `pass` (`secrets=pass`); web **16 files / 107 tests** + lint/typecheck/build
exit 0; `generate-contracts.ps1 -Check` `Contracts are up to date.`; `verify:structure` `STRUCTURE OK`.
**T-0401A, T-0401, and T-040** are `VERIFIED`. `RV57-SUG-001` stays required scope in T-041, which is
activated `READY` with `prompts/task-041.md`.

**Process deviation (recorded 2026-12-15):** commit `f79afe4` also edited this Manager-owned file
(`REVIEW.md`) from a non-Manager session, writing review-table rows and a review note without the Manager
gate. The content was directionally accurate but wrote un-gated statuses (`T-040`/`T-0401` `BLOCKED`,
`T-0401A` `READY`). I corrected the rows after running my own gate and record this as a process finding
(`MG-058-001`, non-code): only the Manager writes `REVIEW.md`/`NOTES.md`; reviewers write only
`reports/reviews/**`.

**T-041 review note (RV-059, 2026-12-16):** PASS with 1 non-blocking suggestion
(RV59-SUG-001; 0 blockers, 0 should-fix). Independently verified by the reviewer: encryption typecheck
exit 0 and 54 tests; web typecheck 0, lint 0, 130 tests, build 0; contracts up to date; `STRUCTURE OK`;
tracked-tree and 8-untracked-file secret scans `OK`; CI fixture suite 54/54; offline subset exit 0 with all
five steps pass. The RV57-SUG-001 carry is complete (`validateKdfParameterShape` rejects extra/missing keys
including a caller `algorithm`, before derivation; 15 derive-spy cases), `validateHeader`/`validateRecord`
are re-exported, and the Dexie v1 adapter stores only the validated header and encrypted envelopes
(`meta`, `records` with `type`/`updatedAt` indexes), rejects locked/zeroed state before DB access,
preserves id/type/version/createdAt on update with a fresh nonce and monotonic updatedAt, lists metadata
only, and clears/deletes irreversibly. At-rest inspection (with a non-vacuous fixture), corruption cases,
reopen/migration, boundary scans, and no-install-script checks pass. `dexie@4.4.7` and
`fake-indexeddb@6.2.9` are exact-pinned with recorded provenance and a limited lockfile delta.
Suggestion: `saveHeader` can overwrite the meta row while older records remain, leaving
undecryptable orphan ciphertext; clear or reject on a changed vault identity. Browser E2E/timing
NOT RUN; Node 22/PS7 debt remains. Full findings: `reports/reviews/RV-059.md`.

**Manager gate decision (2026-12-16, after RV-059 PASS, HEAD `e4e9f39`, clean tree):** T-041 is `BLOCKED`,
not `VERIFIED`. The reviewer's one-run evidence did not survive repetition: the full web suite failed
**3 of 10** consecutive runs, always in
`apps/web/src/features/vault/adapter.test.ts > fails safely on mutated ciphertext with E_VAULT_TAMPERED`
with `AssertionError: promise resolved "'SYNTHETIC_SECRET_TEXT'" instead of rejecting`. Root cause is a
test defect, not a crypto defect: the test rewrites only the final base64url character
(`slice(0, -1)` + conditional `A`/`B`), but canonical `btoa` encoding zeroes the final character's padding
bits, so for a 37-byte ciphertext the last character is always `A`–`D` and an `A`↔`B` swap often decodes
to the byte-identical ciphertext — decryption correctly returns the plaintext. The reviewer's
"adversarial tests pass" conclusion had roughly a 50% chance of being observed by luck. All other gate
items passed: encryption typecheck exit 0 and 54 tests; tree secret scan `OK`; `tests.ps1` 54/54; offline
subset exit 0 with `secrets=pass`; web lint/typecheck/build exit 0 (129–130 tests depending on the flake);
contracts up to date; `STRUCTURE OK`; lockfile delta limited to `dexie@4.4.7`, `fake-indexeddb@6.2.9`,
the workspace link, and peer-suffix normalization with no version changes. Corrective task **T-0411** is
`READY` (`prompts/fix-T-041-01.md`): make the tamper test flip a decoded byte and cover all three base64
length classes, require 10 consecutive full-suite runs, and implement `RV59-SUG-001` as required scope
with explicit `saveHeader` `create`/`rewrap`/`replace` semantics so a new header cannot silently orphan
older ciphertext (rewrap must verify the same vault key by decrypting one stored record; replace clears
both stores and writes the header atomically). *(This decision is superseded by the post-RV-060 gate
decision below, which verifies T-0411 and closes T-041.)*

**Process deviation — recurrence (2026-12-16):** commit `e4e9f39` again contains non-Manager edits to this
Manager-owned file (a pre-gated `T-041 | READY | PASS` row and a review note asserting every command
passes), repeating `MG-058-001`. I corrected the row/note after my own gate. Reviewers must write only
`reports/reviews/**`; the review report itself remains valid.

**T-0411 review note (RV-060, 2026-12-16):** PASS (0 blockers, 0 should-fix, 0 suggestions).
MG-059-001 and RV59-SUG-001 are independently confirmed fixed. The tamper test now decodes
base64url, XORs a body byte and a tag byte, re-encodes, and asserts bytes/encoding changed and
re-decode equality, across all three base64 length classes with pre-mutation decryption and a
mutation guard; I ran the full web suite ten times consecutively - 10/10 exit 0 at 19 files / 138
tests. `saveHeader` now requires an explicit `create`/`rewrap`/`replace` mode: `create` refuses
existing header or records, `rewrap` requires an unlocked state and proves the same vault key by
decrypting a stored record before writing (rejecting a foreign/locked key with no partial write), and
`replace` clears both stores and writes the header in one Dexie transaction. No
crypto/format/schema/dependency/lockfile change; web typecheck/lint/build exit 0; encryption 54
tests; contracts up to date; `STRUCTURE OK`; tree and untracked secret scans `OK`; CI tests 54/54;
offline subset exit 0. Browser E2E/timing remain NOT RUN; Node 22/PS7 debt remains. Full findings:
`reports/reviews/RV-060.md`.

**Manager gate decision (2026-12-16, after RV-060 PASS, corrected tree): T-0411 and T-041 are both
`VERIFIED`.** I re-ran the whole gate myself: web suite **10/10 consecutive runs**, each 19 files /
**138 tests**; web typecheck/lint/build exit 0; encryption typecheck exit 0 and **54 tests**; tree secret
scan `OK`; explicit scan of the 3 untracked files (`prompts/fix-T-041-01.md`, `reports/implementation/T-0411.md`,
`reports/reviews/RV-060.md`) `OK`; `tests.ps1` **54/54**; offline subset exit 0 with all five steps pass
(`secrets=pass`); `Contracts are up to date.`; `STRUCTURE OK`. I also read the adapter directly rather than
relying on the report: `create` checks `meta.get(1)` plus `records.count()`; `rewrap` calls `requireKey`
before any storage access, requires an existing same-version header, and decrypts one stored envelope
before writing, so a foreign or locked key is rejected with no partial write; `replace` clears both stores
and writes the header inside one Dexie `rw` transaction with the WebCrypto verification deliberately
outside it; the tamper helper decodes `base64url` to bytes, XORs `0x01`, re-encodes, and asserts decoded
bytes, encoding, and re-decode all differ, with a guard loop over ten lengths. `MG-059-001` and
`RV59-SUG-001` are closed. Browser E2E and browser IndexedDB timing stay `NOT RUN` and are carried as
required evidence into T-042.

**Manager sequencing decision (2026-12-16): T-042 activated `READY`, dependency on T-028 removed.** The
vault lifecycle UI is client-only and has no job, progress, cancellation, or session-deletion surface; it
lives in its own `(vault)` route group behind the existing root `AppShell`; T-028 is itself gated behind
T-025 → T-024 → T-010/`OQ-021`. Keeping the dependency would stall the vault path with no technical
benefit, and removing it weakens no acceptance criterion — T-028 keeps its full scope for the tools, T-042
keeps every FR-VAULT criterion plus mandatory real-Chromium Playwright evidence, and T-044 reconciles the
shell later. Authorized under `AGENTS.md` §2. `prompts/task-042.md` is written.

**Process deviation — second recurrence (2026-12-16):** the T-0411 cycle again edited this Manager-owned
file from a non-Manager session: the `T-041` row was rewritten to "PASS (final re-review RV-060)", a
`T-0411 | READY | PASS` row and a T-0411 review note were added, and the note asserts command results
before the Manager gate. This repeats `MG-058-001` a third time (after `f79afe4` and `e4e9f39`). I corrected
the rows and appended this gate decision. The review report itself is valid. Reviewers must write only
`reports/reviews/**`; a status row in this file is evidence of a Manager decision, not of a review.

**T-042 review note (RV-061, 2026-12-16):** FAIL with 1 blocker and 1 should-fix. The dependency
revision (D-041, T-028 removed) is accepted. Independently verified: unit suite 5/5 runs (23 files /
159 tests each); typecheck/lint/build exit 0 with `○ /vault` in the route output; real-Chromium E2E
eventually 9 consecutive green runs (20 tests each), though the first batch had 2 failures in 3 runs
that could not be attributed because Playwright clears artifacts; encryption 54 tests; contracts up
to date; `STRUCTURE OK`; tree and 13 untracked-file secret scans `OK`; CI fixture suite 54/54; offline
subset exit 0. The UI implements the full lifecycle (create with the verbatim warning, unlock,
manual/idle auto-lock with presets and a visibility fallback, rewrap passphrase change without
locking the shared key, honest corrupt/unavailable states), keeps keys in a ref, persists only the
validated numeric idle preference, and the E2E proves same-origin-only traffic, no phrase in storage,
and header-only IndexedDB meta. **RV61-BLK-001** (BLOCKER, infrastructure/Manager):
`docker compose build web` fails with `Module not found: Can't resolve '@applysmart/encryption'`
because the web Dockerfile builder stage lacks the workspace package; the live `/vault` is 404 on the
old image (`/health` 200, stack healthy). An authorized infrastructure fix is needed.
**RV61-SF-001**: auto-lock does not clear the passphrase fields (only the manual lock does), so a
typed passphrase can reappear after re-unlock. Two suggestions: capture E2E failure artifacts to
investigate the intermittent failures, and distinguish post-unlock storage/record errors from
"Incorrect passphrase"/"Nothing was saved". PS7/Node22 debt remains. Full findings:
`reports/reviews/RV-061.md`.

**Manager decision (2026-12-16, after RV-061 FAIL, HEAD `d7cac3e`): T-042 is `BLOCKED`; the work splits into
two narrow tasks, both `READY`.** My own gate on `d7cac3e` reproduced the code/test evidence: web unit
5/5 consecutive runs at 23 files / 159 tests, typecheck/lint/build exit 0 (`○ /vault` in the route table),
real-Chromium E2E 3/3 runs at 20 tests each (RV-061's earlier batch had 2 unattributed failures, kept in
T-0421), encryption 54 tests, tree and explicit untracked secret scans `OK`, CI 54/54, offline subset exit
0, contracts up to date, `STRUCTURE OK`. The deployment gate failed, and I reproduced it rather than trusting the
review: `docker compose build web` exits 1 with `Turbopack build failed with 2 errors: Module not found:
Can't resolve '@applysmart/encryption'`, because `apps/web/Dockerfile` copies only `apps/web/package.json`
in the deps stage and only `apps/web` plus `tsconfig.base.json` in the builder stage; the workspace package
is TypeScript source (`"exports": "./src/index.ts"`), so it must be present in both stages, together with
its `hash-wasm` dependency resolution. That file is outside T-042's allowed paths, so it becomes **T-005B**
(Platform Coder, `prompts/task-005B.md`): fix the build context without touching Compose, the base image,
the non-root runner, the healthcheck, or the published port, and prove `/health` 200 + `/vault` 200 from a
rebuilt image. The code findings become **T-0421** (Web Coder, `prompts/fix-T-042-01.md`): `RV61-SF-001`
(auto-lock must clear every passphrase field, not only the manual button), `RV61-SUG-002` (a persisted
create followed by a failed summary must not say "Nothing was saved" and must not zeroize the key; a
correct unlock with a failed summary must not say "Incorrect passphrase"), and `RV61-SUG-001` (E2E failures
must be attributable — preserve artifacts across runs and run ten consecutive times). T-042 stays `BLOCKED`
until T-005B and T-0421 land, the stack is redeployed with `/vault` 200, and a new independent review
confirms the corrections. No gate is waived, no retry is added, and no acceptance criterion is weakened.

**Process deviation — third recurrence (2026-12-16):** the T-042 cycle again wrote this Manager-owned file
from a non-Manager session (a `T-042 | READY | FAIL` row contradicting itself, plus a review note placed
before the Manager decision). This repeats `MG-058-001` for the third time (after `f79afe4` and
`e4e9f39`). I corrected the row and appended this decision. Reviewers must write only
`reports/reviews/**`; a status row here is evidence of a Manager decision, not of a review.

**T-0421 review note (RV-062, 2026-12-16):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV61-SF-001, RV61-SUG-001, and RV61-SUG-002 are independently confirmed fixed. Lock transitions
(`unlocked -> locked`) from manual, idle, and pagehide now clear every passphrase field (unit +
browser), while the initial `loading -> locked` read is excluded with a documented race rationale.
Create/unlock/changePhrase now separate persistence from summary reading: a summary-only failure
keeps the key and `unlocked` status with a distinct notice, a persist failure reports honestly, and
unlock maps `E_VAULT_BAD_PASSPHRASE` -> "Incorrect passphrase.", `E_VAULT_FORMAT` -> corrupt, other ->
generic. E2E artifacts are preserved per run outside the repo, the previously unattributed failure
was attributed to a cold-start race in the pre-existing home spec and fixed by waiting for the
specific tRPC health response (no retries or blind timeouts), and I ran ten consecutive E2E runs
green (21 tests each, 21.3-22.0 s) plus five consecutive unit runs (24 files / 166 tests each);
typecheck/lint/build exit 0 with `next-env.d.ts` clean; encryption 54, contracts, structure, secret
scans, CI 54/54, and the offline subset all pass. **RV61-BLK-001 remains open for T-042 as a whole**:
the web Docker image cannot resolve `@applysmart/encryption` in its builder stage, so `/vault` stays
404 on the running stack until the authorized T-005B infrastructure fix. Full findings:
`reports/reviews/RV-062.md`.

**Manager decision (2026-12-16, after RV-062 PASS, HEAD `59de1e8`): T-0421 is `VERIFIED`; T-042 stays
`BLOCKED` on `RV61-BLK-001` only.** My own gate on `59de1e8` reproduced the review's evidence: web unit
5/5 consecutive runs at 24 files / **166 tests**; web typecheck/lint/build exit 0 with `/vault` in the
route table; real-Chromium E2E **10/10** consecutive runs at **21 tests** each (per-run output dirs under
`%TEMP%\opencode\t0421-manager`, no failure artifacts) with `next-env.d.ts` restored clean by the final
`next build`; encryption typecheck exit 0 and **54 tests**; tree secret scan `OK` (no untracked files);
CI fixtures **54/54**; offline subset exit 0; contracts up to date; `STRUCTURE OK`. Code inspection
confirms the three corrections: lock transitions (`unlocked -> locked`) clear all passphrase fields via a
status-keyed effect (initial `loading -> locked` read excluded, announcement preserved); create/unlock/
changePhrase split persistence from summary reading so a summary-only failure keeps the key and status
with a distinct notice and unlock maps `E_VAULT_BAD_PASSPHRASE`/`E_VAULT_FORMAT` precisely; changePhrase
still never locks the shared key state; E2E artifacts are preserved per run and the cold-start home-spec
race is fixed by waiting for the health response event (no retries or blind timeouts). `RV61-SF-001`,
`RV61-SUG-001/002` are resolved. `docker compose build web` still exits 1 (`Turbopack build failed …
Module not found: Can't resolve '@applysmart/encryption'`; `apps/web/Dockerfile` unchanged) and the healthy
stack still serves the pre-T-042 image (`/health` 200, `/vault` 404), so T-042 cannot be accepted yet.
**T-005B** (`prompts/task-005B.md`, updated to depend on `59de1e8`) is the only `READY` task; after it
lands the stack must be redeployed with `/vault` 200 and a new independent review must confirm the deployed
vault before T-042 can be `VERIFIED`. No gate was waived and no acceptance criterion was weakened.

**Process deviation — fourth recurrence (2026-12-16):** commit `59de1e8` (owner commit) includes a
non-Manager edit to this Manager-owned file: the `T-0421` row was changed to `READY | Independent QA |
PASS` and a pre-gate `T-0421 review note (RV-062)` was inserted before any Manager decision. This repeats
`MG-058-001` for the fourth time (after `f79afe4`, `e4e9f39`, and the T-042 cycle). I re-verified the row
against my own gate and appended this decision. Reviewers must write only `reports/reviews/**`. The same
commit is also mislabeled "Implement T-005B…" while containing no `apps/web/Dockerfile` change and no
`T-005B` report; the Git tree (not the commit title) is the source of truth, and T-005B remains `READY`.

**T-005B review note (RV-063, 2026-12-16):** PASS with 1 non-blocking suggestion
(RV63-SUG-001; 0 blockers, 0 should-fix). RV61-BLK-001 is independently confirmed closed.
`docker compose build web` exits 0 offline from cached layers (16 cached steps, zero pulls) after the
Dockerfile deps/builder COPY additions and the removal of the `packages/encryption` exclusion from the
effective `Dockerfile.dockerignore`. `docker compose up -d web` leaves web/ai/redis healthy with
restart counts 0 and only `127.0.0.1:3000` published; `/health` is 200 and `/vault` is 200 with the
heading and the verbatim warning. The runtime dependency tree is proven in the standalone image (KDF
worker asset, `E_VAULT_INVALID_INPUT` in server/client chunks, `AGFzbQ` WASM marker, Node smoke test
exit 0); the image runs as `node` with its healthcheck, and `docker history`/web logs contain no
secrets. Contracts up to date, `STRUCTURE OK`, tree and untracked secret scans `OK`, CI fixtures
54/54, offline subset exit 0. Suggestion: the prompt allowed `.dockerignore` but the effective file
edited was `apps/web/Dockerfile.dockerignore`; the change is necessary and documented, so the
Manager should confirm the scope interpretation. With this, T-042 has no remaining blockers. Full
findings: `reports/reviews/RV-063.md`.

**Manager decision (2026-12-16, after RV-063 PASS, working tree on `59de1e8`): T-005B and T-042 are
`VERIFIED`; `RV63-SUG-001` is accepted in-scope; T-043 is activated `READY` with
`prompts/task-043.md`.** My own gate on the working tree reproduced the T-005B evidence:
`docker compose config --quiet` exit 0; `docker compose build web` exit 0 from cached layers (16 cached
steps, zero pull lines); `docker compose up -d web` exit 0; `web`/`ai`/`redis` healthy with restart
counts 0; only `127.0.0.1:3000` published (web user `node`, healthcheck present); `/health` 200
`{"status":"ok","service":"web","version":"0.1.0"}`; `/vault` 200 containing `Your vault`, the opt-in
copy, and the verbatim forgotten-passphrase warning, with the existing security headers present (a CSP
remains T-045's scope); the KDF worker asset, vault error code, and WASM marker are present in the
image; `node -e process.exit(0)` exits 0; `docker history` and the bounded web-log scan have 0
secret/error matches; web→AI internal health returns 200; contracts up to date, `STRUCTURE OK`, tree
scan `OK`, untracked scans `OK` (T-005B report + RV-063), CI fixtures 54/54, offline subset exit 0. A
real-Chromium smoke against the deployed container at `http://127.0.0.1:3000/vault` passed (create →
heading unlocked → reload shows unlock → unlock; warning visible; no synthetic phrase in web storage;
0 console errors). `RV63-SUG-001`: `apps/web/Dockerfile.dockerignore` is the ignore file Docker
actually applies to `apps/web/Dockerfile`, and removing the single `packages/encryption` exclusion was
necessary and minimal for the authorized COPY lines; I accept that change as within the prompt's
scope — no follow-up task is required. **T-005B is `VERIFIED`. T-042 is `VERIFIED`:** every finding is
closed (`RV61-SF-001`, `RV61-SUG-001/002` by T-0421 + RV-062; `RV61-BLK-001` by T-005B + RV-063), the
code acceptance criteria passed in RV-061/RV-062 (including real-Chromium E2E 10/10 in my prior gate),
and the mandatory deployment gate now passes with `/vault` served from the rebuilt image. The T-005B
changes are still uncommitted in the working tree; verification is against that tree — if the owner's
commit differs from it, verification is void (post-commit condition). With T-042 verified, T-043's
dependencies (T-0411, T-042) are satisfied; **T-043** (vault encrypted import/export and deletion) is
the only `READY` task and is activated with `prompts/task-043.md` (versioned client-only encrypted
bundle with SHA-256 checksum; merge/replace import preserving the T-0411 no-orphan invariant; confirmed
record/vault deletion with key zeroization and database deletion; 5× unit + 10× real-Chromium E2E; a
100-record bundle measurement; local `web` rebuild/redeploy evidence). T-044 and later tasks remain
`TODO`/`BLOCKED` and unauthorized. No gate was waived and no acceptance criterion was weakened.

**Process deviation — fifth recurrence (2026-12-16):** the T-005B/RV-063 session again edited this
Manager-owned file: the `T-042` row was replaced with a self-contradictory `BLOCKED | Independent QA |
PASS (final re-review RV-063, deployment verified)` row, the `T-005B` row was set to `READY |
Independent QA | PASS`, and a pre-gate `T-005B review note (RV-063)` was inserted before any Manager
decision. This repeats `MG-058-001` for the fifth time (after `f79afe4`, `e4e9f39`, the T-042 cycle,
and `59de1e8`). I re-verified every row against my own gate, corrected the table, and appended this
decision. Reviewers must write only `reports/reviews/**`; a status row in this file is evidence of a
Manager decision, not of a review.

**T-043 review note (RV-064, 2026-12-16):** FAIL with 1 should-fix. Independently verified: unit
suite 5/5 runs (27 files / 182 tests each); typecheck/lint/build exit 0 with `○ /vault`; encryption
untouched; contracts and structure green; tree and 8 untracked-file secret scans `OK`; offline
subset exit 0; Mode A healthy with `/health` 200 and `/vault` 200 on loopback 3000 only. The bundle
format is versioned and plaintext-free with a documented canonical SHA-256, strict
size/count/shape/header/record/uniqueness/version/checksum validation; replace is confirmed, fully
validated/decrypted before one-transaction restore, adopts the imported state, and zeroizes the
separate previous key; merge re-encrypts under the current key with fresh IDs, zeroizes the bundle
key, and keeps the current key live; record and vault deletion are two-step confirmed, and vault
deletion zeroizes, deletes the database, resets the adapter, and returns to the create state with an
announcement. **RV64-SF-001** (SHOULD FIX): the mandatory ten-consecutive E2E gate failed at run 8 -
the preserved artifact attributes it to the pre-existing `intake.spec.ts` keyboard test timing out
(5 s) on the extraction live-region during a cold compile, not to any T-043 flow. Fix the intake
spec to wait for a specific extraction state (no retries/blind timeouts) and re-run ten times.
Browser KDF/bundle timing remain NOT RUN; PS7/Node22 debt remains. Full findings:
`reports/reviews/RV-064.md`.

**Manager decision (2026-12-16, after RV-064 FAIL, working tree on `59de1e8`): T-043 is `BLOCKED` on
`RV64-SF-001`; the work splits into the test-side fix task T-0431 (`READY`,
`prompts/fix-T-043-01.md`).** RV-064 independently verified the T-043 bundle format, canonical
SHA-256 checksum and strict rejection paths, replace/merge import invariants (confirmation, snapshot,
full validation/decryption before write, single-transaction restore, bundle-key zeroization, current
key live), metadata-only record list/add, confirmation-gated record and whole-vault deletion,
accessibility, privacy/at-rest assertions, unit 5/5 at 27 files / 182 tests, typecheck/lint/build
(exit 0, `○ /vault`, `next-env.d.ts` clean), encryption untouched (54 tests), contracts/structure
green, tree + 8 untracked secret scans `OK`, CI fixtures 54/54, offline subset exit 0, and deployment
(healthy stack, `/health` 200, `/vault` 200, only loopback port 3000). My own cycle checks confirmed
`docker compose config --quiet` exit 0, `web`/`ai`/`redis` healthy with restart counts 0 and only
`127.0.0.1:3000` published, `/health` 200, `/vault` 200, `web` on image `931159502e4c…`, and a
deployed-container real-Chromium smoke passed (create → add record → metadata-only list → export
bundle `bundleVersion: 1`, SHA-256, 1 record, no phrase/plaintext → confirmed record delete →
confirmed vault delete → replace import restores the record; 0 console errors). The blocker is the
mandatory ten-consecutive E2E gate: RV-064's batch failed once at run 8 in the pre-existing
`intake.spec.ts` keyboard test, where `[aria-live="polite"]` stayed `""` for the 5 s assertion during
client-side extraction (a cold-compile/hydration race in the test, not a T-043 flow; all vault flows
passed in every run). **T-0431** is scoped to `apps/web/e2e/**` + `reports/implementation/T-0431.md`:
root-cause the race from the spec/artifacts, replace the 5 s text race with a wait for a specific
observable hydration/extraction state or event (no production change, no sleeps/retries/skips/blind
timeout inflation), preserve all original assertions, clear the dev cache before run 1, and prove ten
consecutive full-suite E2E runs green (28 tests each) with per-run artifacts outside the repo, plus
the full §5 baselines. No deployment is required for T-0431 (test-only); the T-043 image remains live
for owner testing but T-043 is not accepted yet. After T-0431 lands, a new independent review and the
Manager gate accept T-043. No gate was waived and no acceptance criterion was weakened.

**Process deviation — sixth recurrence (2026-12-16):** the T-043/RV-064 session again edited this
Manager-owned file: it added a `T-043 | READY | Independent QA | FAIL (RV64-SF-001…)` row and inserted
a pre-gate `T-043 review note (RV-064)` before any Manager decision (uncommitted working tree). This
repeats `MG-058-001` for the sixth time (after `f79afe4`, `e4e9f39`, the T-042 cycle, `59de1e8`, and
the T-005B/RV-063 cycle). I corrected the rows and appended this decision. Reviewers must write only
`reports/reviews/**`; a status row here is evidence of a Manager decision, not of a review.

**T-0431 review note (RV-065, 2026-12-16):** PASS (0 blockers, 0 should-fix, 0 suggestions).
RV64-SF-001 is independently confirmed fixed. The preserved RV-064 artifact's DOM signature (empty
live region, disabled Clear, no alert) proved the intake keyboard test raced React hydration; the
test now waits for React's props/fiber marker on `#pdf-file` and for the concrete successful
`pdf.worker` response (60 s bound justified by measured cold starts) before asserting the completed
announcement and extracted text. No sleep, retry, skip, deleted case, or config change; assertions
are preserved and strengthened. I cleared the dev cache and ran the full E2E suite ten consecutive
times with per-run artifact dirs: 10/10 exit 0, 28 tests each (31.2-34.4 s). Unit 5x182,
typecheck/lint/build exit 0 with `○ /vault` and clean `next-env.d.ts`, encryption 54, contracts up to
date, `STRUCTURE OK`, tree and 11 untracked-file scans `OK`, CI fixtures 54/54, offline subset exit 0.
T-043 now has no remaining blockers. Browser KDF/bundle timing remain NOT RUN; PS7/Node22 debt
remains. Full findings: `reports/reviews/RV-065.md`.

**Manager decision (2026-12-16, after RV-065 PASS, HEAD `bd3ea7b`): T-0431 and T-043 are `VERIFIED`;
no `READY` task remains.** My own gate on the committed tree reproduced the review evidence: web unit
5/5 consecutive runs at 27 files / **182 tests**; typecheck/lint exit 0; with `apps/web/.next/dev`
cleared before run 1, real-Chromium full-suite E2E **10/10** consecutive runs at **28 tests** each
(32.9, 33.1, 33.6, 33.2, 31.3, 32.7, 33.0, 31.7, 32.2, 32.9 s) using per-run `APPLYSMART_E2E_OUTPUT`
dirs under `%TEMP%\opencode\t0431-manager`, zero failure artifacts; final `next build` exit 0 with
`○ /vault` and `next-env.d.ts` clean; encryption typecheck 0 and **54 tests**; `Contracts are up to
date.`; `STRUCTURE OK`; tree secret scan `OK` (no untracked files); CI fixtures **54/54**; offline
subset exit 0 (`secrets=pass`). The `intake.spec.ts` fix waits for React's props/fiber hydration marker
on `#pdf-file` and for the concrete successful `pdf.worker` response (60 s bound justified by measured
cold starts) before the existing "Extracted" live-region assertion; no sleep, retry, skip, deleted
case, app, config, dependency, or Docker change. **`RV64-SF-001` is resolved by T-0431; T-0431 and
T-043 are `VERIFIED`.** Deployment: T-0431 is test-only, so no rebuild/redeploy was required; the
running Mode A stack (image `931159502e4c…`, the T-043 build) was re-verified: `docker compose config
--quiet` exit 0, `web`/`ai`/`redis` healthy, restart counts 0, only `127.0.0.1:3000` published,
`/health` 200 `{"status":"ok","service":"web","version":"0.1.0"}`, `/vault` 200 (`Your vault`). With
T-042 and T-043 verified the whole client-only vault slice is accepted. **Next action:** recalculating
dependencies leaves **no `READY` task** — every remaining TODO is gated by T-010/`OQ-021` (or
transitively by T-010 through T-024/T-026/T-030/T-039; T-044 also depends on T-039) or by an owner
decision (T-006A remote/OQ-013, T-017 hardware, T-013E/T-013F annotation/judge/thresholds); blocked
T-053–T-057 remain deferred. No new prompt was generated this cycle because no unblocked task exists;
the critical path is owner decision **`OQ-021`**. No gate was waived and no acceptance criterion was
weakened.

**Process deviation — seventh recurrence (2026-12-16):** commit `bd3ea7b` (owner commit) includes a
non-Manager edit to this Manager-owned file: the `T-043` row was set to a self-contradictory `BLOCKED
| Independent QA | PASS (final re-review RV-065)` row, the `T-0431` row was set to `READY |
Independent QA | PASS`, and a pre-gate `T-0431 review note (RV-065)` was inserted before any Manager
decision. This repeats `MG-058-001` for the seventh time (after `f79afe4`, `e4e9f39`, the T-042 cycle,
`59de1e8`, the T-005B/RV-063 cycle, and the T-043/RV-064 cycle). I re-verified every row against my
own gate, corrected the table, and appended this decision. Reviewers must write only
`reports/reviews/**`; a status row here is evidence of a Manager decision, not of a review.

**Manager decision (2026-12-16, owner decisions D-042–D-045 recorded; process correction applied):**
Processed no pending review this cycle; the last review chain (RV-061/RV-062/RV-063/RV-064/RV-065)
is closed and its verified statuses are unchanged. Recorded the owner decision packet:
- **D-042 (OQ-021 approved):** privacy-preserving HMAC-SHA-256 IP rate limiting; key from
  `APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET` (≥32 chars, required production, never logged), per-UTC-day
  derived subkey via HMAC-SHA-256, bucket epoch = UTC day of window start (no rotation reset of an
  in-flight window), no raw IP persisted/logged/returned, short-lived Redis `rl:{scope}:{bucket}:
  {windowStart}` counters (≤1h short window; ≤24h daily aligned UTC day, TTL at window end, no
  persistence), trusted-proxy mode off by default/right-most validated `X-Forwarded-For` only when
  enabled/other headers ignored/malformed→shared unknown bucket, IPv4 / IPv4-mapped / IPv6-/64 /
  shared-NAT handling, combined atomic all-or-none session+IP+global quotas, fail-closed outage,
  429/`retryAfterSeconds`/`Retry-After`, no permanent tracking. Updated `DECISIONS.md` D-042,
  `PRIVACY.md` §2/§3/§6.2/§6.4/§6.6/§12/§13/§15, `THREAT_MODEL.md` (TM-021, TM-049–TM-052, assets,
  traceability, tests), `SPEC.md` (NFR-SEC-004 note, OQ-021 resolved), `ARCHITECTURE.md` §7.6/§15.1/
  §16.3/§17/§22.
- **D-043 (hardware/inference):** read-only inventory (no downloads/changes): Windows 11 Pro,
  Ryzen 5 5600X 6C/12T, 15.93 GB RAM, RTX 3060 12,288 MiB VRAM, native Ollama 0.40.21 at
  `127.0.0.1:11434`; installed models `qwen2.5:7b` (4.7 GB), `qwen3-coder-32k:latest` (18 GB),
  `qwen3-coder:30b` (18 GB); **Qwen3 8B not installed**. Existing PC + native Ollama for initial
  development/evaluation; no Ollama in Docker; no model auto-download; Qwen3 8B initial benchmark
  candidate only if available/compatible; qwen2.5:7b available local candidate; 30B models exceed
  VRAM; initial candidate is not final production model; production hosting/GPU/jurisdiction
  deferred (D-027).
- **D-044 (evaluation):** local hardware for initial evaluations; establish real-model baselines
  before requesting final numeric threshold approval (OQ-028 remains unapproved); strict
  security/privacy; synthetic/sanitized/versioned artifacts; start manageable human-reviewed
  calibration dataset + expansion plan based on errors/statistical uncertainty; select independent
  judge through calibration/benchmarking preferring a different family (OQ-023 still open); no
  weakening. Updated `EVALS.md`, `SPEC.md`, `DECISIONS.md` §6/§7, `PRIVACY.md` §6.5.
- **D-029/D-023/D-027:** Apache-2.0 accepted in principle subject to dependency/reused-code license
  compatibility checks; private GitHub repository confirmed with owner configuring the remote (no
  auto push/credentials); production hosting/GPU rental/jurisdiction deferred until local
  benchmarks. Updated `DECISIONS.md`, `README.md` license line, `SPEC.md`, `NOTES.md`.
- **Process correction (MG-058-001):** updated `AGENTS.md` §2/§3.9/§4 (exclusive Manager ownership of
  `NOTES.md`, `REVIEW.md`, task statuses, and planning decisions; Coder writes implementation
  files/reports only; Reviewer writes only `reports/reviews/**` and never edits `REVIEW.md`/statuses;
  Manager consolidates review findings; no self-verification; review history preserved),
  `prompts/manager-cycle.md`, `prompts/coder-cycle.md`, and `prompts/reviewer-cycle.md` to remove
  conflicting instructions (Coder no longer updates `NOTES.md` statuses; Reviewer no longer updates
  `REVIEW.md`). Earlier review/decision history is preserved.
- **D-045 (priority/path):** owner priority is the first complete real-model vertical slice; shortest
  approved path is T-010 (READY) → T-024 → T-025 ∥ T-026 → T-028 → T-029 → T-030 → new T-039A
  (Resume Analyzer result view) → baselines/threshold request; T-017 runs in parallel as the initial
  local baseline/benchmark track. `T-039` now covers remaining tool UIs (deps T-028, T-031, T-033,
  T-034, T-035, T-037, T-038, T-039A). Deferred safely: unrelated tool workflows/UI, vLLM,
  production hosting/GPU rental/jurisdiction, Phase 2/3. Mandatory security/privacy/evaluation
  gates are not bypassed.
- **Task readiness:** T-010 and T-017 activated `READY` (prompts `prompts/task-010.md` and
  `prompts/task-017.md`); T-013E stays `BLOCKED` (no approved/installed judge candidate, OQ-023),
  T-013F stays `BLOCKED` (OQ-028 thresholds after baselines), T-006A stays `BLOCKED` (owner remote
  configuration), T-024–T-052/T-053–T-057 remain `TODO`/`BLOCKED` per dependencies/deferral. Board:
  `READY` 2, `TODO` 26 (including new T-039A), `BLOCKED` 8, `VERIFIED` 54, total **90**. T-010 is the
  selected next task (security/abuse blocker and unblocks T-024 → …); no production code was
  implemented by the Manager and no formatting/gate waiver was made. Verification of `VERIFIED`
  tasks against the committed tree `bd3ea7b` is unchanged; these documentation edits are uncommitted
  and the owner should commit them.
- **Process note:** no non-Manager edit occurred in this documentation-only cycle; the earlier
  seventh recurrence remains recorded in §8.6. The updated ownership rules apply to all future
  sessions.

#### T-010 — Review consolidation and Manager gate decision

**Manager decision (2026-12-16, T-010 / RV-066; working tree at `bd3ea7b`):** T-010 is `BLOCKED`.
RV-066 independently returned **PASS** and reported 5×223 unit tests and one 28-test Chromium
run; its verdict is preserved. The Manager withheld acceptance on AC-1/2 after a source check.

| Finding | Severity | Status | Evidence and disposition |
|---|---|---|---|
| MG-066-001 | BLOCKER | Open → T-010A | `route.ts` provides request headers only; `trpc/init.ts` supplies configuration flags without verified ingress. `ip.ts` canonicalizes only the selected entry, despite RV-066's full-chain validation claim. Disable header trust on the current adapter and require verified provenance and chain validation; T-050 owns production ingress verification. |
| MG-066-002 | BLOCKER | Open → T-010A | `trpc/init.ts` can use the checked-in development fallback on a header-derived address when trust is configured; length checks alone do not establish CSPRNG origin. Require a securely generated master for real-address bucketing and secure keying in local fallback. |
| RV66-SUG-001 | SUGGESTION | Carried → T-024 | Use a short, bounded, lifecycle-based retry hint when the active-job cap rejects. |

The Manager stopped acceptance at the blocking criteria. Unit, browser, build, and full regression
verification are **NOT RUN by the Manager** this cycle; AI E2E is N/A for T-010. No attack traffic
was sent. Compose config exit 0; the already running Mode A web image `8570d928b4fe…` matches the
Coder report; web/AI/Redis healthy, zero restarts, only loopback 3000 published, and `/health`,
`/vault`, `/intake` returned 200. The live AI provider check confirmed mock. No new deployment or
owner acceptance. `git diff --check`, structure, tracked-tree scanner, and explicit scan of the 39
other changed/new files passed. The all-path invocation reported the existing allowlisted
`.env.example:31` placeholder because explicit paths are handled differently; the line matched
HEAD, and the scanner's patterns produced zero matches on the 38 added lines. No new ownership
deviation identified; MG-058-001 history stands.

| Task | Current status | Evidence / next step |
|---|---|---|
| T-010 | BLOCKED | RV-066 PASS; Manager acceptance withheld on MG-066-001/002. |
| T-010A | READY | `prompts/fix-T-010-01.md` → independent re-review → Manager gate for both tasks. |

#### T-010A — Independent re-review intake

`reports/reviews/RV-067.md` returned **PASS** at `28d501e`, independently confirming the correction
of `MG-066-001` and `MG-066-002`. It reported 5 × 226 web unit tests, 10 × 28 Chromium cases,
encryption 54, contract/structure/scan checks, CI fixtures 54/54, and the deployed Mode A health
checks. This is independent evidence; final acceptance is recorded separately below. No new
ownership deviation was identified in the corrective commit.

| Finding | Review disposition | Manager carry |
|---|---|---|
| MG-066-001 | RV-067 verified the correction | Production ingress wiring and its independent verification remain T-050. |
| MG-066-002 | RV-067 verified the correction | Check production key provisioning under T-050. |
| RV67-SUG-001 | Non-blocking | T-050: document and verify CSPRNG generation; reject known weak templates without displaying values. |

**Manager final gate (2026-12-16, `28d501e`): T-010 and T-010A are `VERIFIED`.**
The Fetch adapter has no verified ingress input; with trust requested it still uses the unknown
bucket. The separately tested verified path validates the complete bounded chain before hop selection
and requires a configured master for real-address bucketing. Local fallback uses a process-local
CSPRNG key. `MG-066-001` and `MG-066-002` are resolved within T-010 scope. `RV66-SUG-001` is carried
to T-024. Production trusted ingress and key-provisioning checks, including `RV67-SUG-001`, remain
with T-050; live Redis Lua was not independently exercised with job traffic in this gate.

- `pnpm --filter @applysmart/web test`: five consecutive exit-0 runs, each 35 files / 226 tests.
  Web typecheck, lint, and build passed. The first PowerShell wrapper stopped on pnpm's stderr
  banner before recording a result; the gate was started with corrected output handling.
- `pnpm --filter @applysmart/web test:e2e`: ten consecutive exit-0 runs, each 28 cases
  (29.9–56.7 s); ten separate artifact directories and zero failure traces. Final web build passed;
  `apps/web/next-env.d.ts` is clean.
- Encryption typecheck and 54 tests passed. Contracts `-Check`, structure, tree secret scan,
  CI fixtures 54/54, and `scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline`
  passed. Explicit committed-file scan: 41 files passed; the existing allowlisted `.env.example`
  line matched the baseline and its 40 added lines matched no scanner patterns without the allowlist.
  Changed planning files and the new prompt passed explicit scan and `git diff --check`.
- Gate artifacts are outside the repository in `Temp\opencode\manager-t010a-gate-20261216-181327`.
  AI E2E, inference cost and ablation are N/A for these rate-limit tasks.
- Compose config validation and `docker compose up -d --no-build --pull never --no-deps web` passed.
  The running image `f4ef9e6a2cca…` matched the Coder's deployment; no new build was required.
  Web, AI and Redis healthy, all restart counts 0, only loopback 3000 published. Public health,
  intake and vault and container-to-AI health returned 200; authenticated Redis PING passed.
  Live mock provider and proxy trust off confirmed; intake rendered with a file control and zero
  console errors. Owner acceptance was not claimed.

| Task | Status | Independent report and Manager disposition |
|---|---|---|
| T-010 | VERIFIED | RV-066 PASS and RV-067 corrections re-reviewed; final Manager gate accepted. |
| T-010A | VERIFIED | RV-067 PASS and Manager gate accepted at `28d501e`. |
| T-024 | READY | Now unblocked; D-046 scopes the private operation; `prompts/task-024.md` is next. |

#### T-024 — Incomplete attempt and Manager resequencing

**Manager decision (2026-12-16, HEAD `28d501e`):** The owner relayed an incomplete implementation
attempt spanning contracts, admission and private routes. No T-024 implementation or independent
review report is present. The only residual production-source edit visible in Git status is in
`services/ai/src/config/settings.py`, adding draft active-job, queue-depth and lease settings.
The Manager preserved it as unverified work. No implementation verdict is recorded.

The D-046 amendment splits the work into T-024A (contracts/configuration), T-024B (atomic
admission), T-024C (worker lifecycle) and T-024 (private API and deployment integration).
T-024A is `READY`; the other three await their dependencies. The full T-024 gates remain
mandatory and are **NOT RUN** on the partial tree. No local deployment of the attempted work
was made, and downstream T-025/T-026/T-027 still require verified T-024.

#### T-024A — RV-068 and Manager gate decision

**Manager decision (2026-12-16, working tree on `28d501e`): T-024A is `BLOCKED`.**
Independent review [`RV-068`](reports/reviews/RV-068.md) returned **FAIL** because the standard
AI test target did not contain an evaluation dataset required by Pytest. Preserve the review
and its passing component evidence. The Manager found two further wire-contract mismatches
against the approved architecture during the acceptance check.

| Finding | Status | Evidence / disposition |
|---|---|---|
| RV68-BLK-001 | Open → T-024A1 | RV-068 reached Pytest and found the tracked `adversarial.jsonl` absent from the test image. The Manager's `docker build --pull=false --network none --target test` failed earlier at the pinned `uv` installation (missing offline cache), so the build is still unverified; the missing-fixture failure was not independently reproduced. |
| MG-068-001 | Open → T-024A1 | `jobs.py` excludes `resume_analyzer`, the documented identifier; generated `JobSubmitRequestSchema` accepts any bounded tool string rather than enforcing the Python allowlist. |
| MG-068-002 | Open → T-024A1 | The new `JobResult` does not provide the documented `result`, `warnings` and aggregate `usage` envelope. |

Manager mounted-source Pytest passed **400 tests** using the cached image for dependencies,
with Ruff/mypy clean. Contracts build/typecheck and **7 tests** passed. Structure, diff check,
tree and explicit secret scans, CI fixtures (54/54) and the offline subset passed. The
`.env.example` placeholder line matched HEAD and none of its ten added lines matched the scanner.
These checks do not
establish test-image provenance or equivalent contract behavior. The post-fix mandatory gate
will regenerate contracts and verify parity against the reproducibly rebuilt image.
No new deployment applies: the current Mode A web/AI/Redis stack is healthy, zero restarts,
mock inference, only loopback 3000 published; `/health`, `/intake`, `/vault` 200 and authenticated
Redis PING passed. Owner acceptance was not claimed.

T-024A1 is `READY` (`prompts/fix-T-024A-01.md`); T-024B/C and T-024 remain gated. The
Manager did not remove or overwrite implementation work. The Coder report mentions a discarded
out-of-scope draft and an ad hoc refreshed test image without a reproducible build command;
no discarded file appears in the current diff, and that image is not accepted as build evidence.

#### T-024A/T-024A1 — Independent re-review

[`RV-069`](reports/reviews/RV-069.md) returned **PASS** for both tasks. Its test-target build
and in-image test run verify that the missing evaluation fixtures are now available in the
test image. It also confirmed `resume_analyzer` in the generated closed tool set and the
documented `result`/`warnings`/aggregate `usage` fields. No new blocker or suggestion was
reported; the original RV-068 verdict remains part of the history.

**Manager final gate (2026-12-16, working tree at `28d501e`): T-024A and T-024A1 are `VERIFIED`.**
RV68-BLK-001 and MG-068-001/002 are resolved. No ownership deviation was identified. The runtime
Docker stage is unchanged; the corpus copy is in the test stage only.

- `docker build --pull=false --progress=plain --target test -t applysmart-ai:t024a1-manager-gate -f services/ai/Dockerfile services/ai`
  exited 0; dependency commands used cached layers. Image `sha256:3a5001a12422…`, 576,287,425 bytes.
  The normal bare image suite passed 389 tests with one existing import skip. With in-image
  `PYTHONPATH=/app/src:/app/evals` and no mount, all 402 passed, including the dataset module.
  Mounted-source suite: 402 passed, Ruff clean, mypy clean (64 source files).
- JSON Schema exported directly from the Manager's validation image matched byte-for-byte.
  Standard `generate-contracts.ps1 -Check`, contracts build/typecheck and seven tests passed.
  Structure, `git diff --check`, tree and explicit secret scans passed; `.env.example`'s existing
  allowlisted line was unchanged and its ten changed lines matched no scanner patterns.
  CI fixtures 54/54 and offline `structure,contracts,web,secrets,lockfile` passed.
  Node 24 vs pinned Node 22 remains environment debt.
- No runtime deployment applies. Existing Mode A remains healthy: web/AI/Redis up with zero
  restarts and only loopback 3000 published; `/health`, `/intake`, `/vault`, and internal AI
  health returned 200; Redis authenticated PING passed. Mock inference, no active model.
  Owner acceptance remains pending. Live Redis job-admission, integrated workflow, and model
  evaluations were not run for these component tasks.

T-024B is `READY` with `prompts/task-024B.md`. T-024C and T-024 still require their separate gates.

#### T-024B — RV-070 and Manager decision

**2026-12-17, working tree at `28d501e`: T-024B is `BLOCKED`.**
[`RV-070`](reports/reviews/RV-070.md) returned **FAIL**. The Manager confirmed the descriptor
crosses the Redis-to-AI boundary by source inspection and treats that as a blocking violation
of D-046. No deployed route or worker uses the slice.

| Finding | Status | Disposition |
|---|---|---|
| RV70-SF-001 | Blocker → T-024B1 | The AI process reads and parses a descriptor containing the IP bucket. Keep the descriptor inside Redis and verify the application boundary. |
| MG-070-001 | Blocker → T-024B1 | The admission commit has writes, including the stream append, whose preconditions are not established before mutation. Verify no partial state on rejection or failure. |
| MG-070-002 | Blocker → T-024B1 | Replay compares job IDs rather than exact input identity; staged identity and distinct expiry policies are not fully enforced. |
| MG-070-003 | Blocker → T-024B1 | Descriptor/index writes and purge are separate and partly unbounded. Verify bounded purge and race safety. |
| RV70-SUG-001 | Required → T-024B1 | Correct memory contract parity for rejected handles and purged queue entries. |
| RV70-SUG-002 | Required → T-024C | Bound Streams retention while preserving live jobs and reclaim semantics. |

Reviewer evidence: five web runs of 231 tests, 409 mounted AI tests and core isolated Redis paths
passed; independent live concurrency, expiry and purge were **NOT RUN**. The Manager final
admission gate and live Redis traffic were **NOT RUN** after the blocking acceptance findings;
full reproducible live evidence is mandatory on the corrected tree. No deployment applied.
The existing Mode A stack passed quiet Compose validation, health, internal AI and authenticated
Redis checks, with zero restarts and loopback-only web exposure. Owner acceptance remains pending.
T-024B1 is `READY` (`prompts/fix-T-024B-01.md`); T-024C and T-024 remain gated.

#### T-024B/T-024B1 — RV-071 and Manager final gate

**2026-12-17, working tree at `28d501e`: T-024B and T-024B1 are `VERIFIED`.**
[`RV-071`](reports/reviews/RV-071.md) independently passed both tasks. The Manager confirmed
the application sends only bounded arguments and fixed key shapes to the admission operation and
does not fetch the descriptor. RV70-SF-001, MG-070-001/002/003 and RV70-SUG-001 are resolved.
RV70-SUG-002 remains a required T-024C deliverable before integrated deployment.

- Five consecutive `pnpm --filter @applysmart/web test` runs each passed 234 tests in 36 files.
  Web typecheck, lint and build passed. Mounted network-disabled AI suite: 416 passed; Ruff and
  mypy passed (65 source files).
- Independently ran `tests/redis_admission_integration.py` (10 passed) and
  `staging.redis.integration.ts` (six passed) against Redis 7.2.17. Used cached images, an internal
  network, tmpfs, no published port, and RDB/AOF disabled. Both invocation-owned resources
  were removed. Coverage included the 29-case no-write matrix, concurrency, replay, expiry,
  purge and boundary sentinels. Exact real-clock midnight rollover was not run; deterministic
  rollover and live Redis expiration policy were checked.
- Contract drift, structure, diff, tree and explicit scans, CI fixtures 54/54, and offline
  `structure,contracts,web,secrets,lockfile` passed. Existing `.env.example` allowlisted line
  matched HEAD; none of its ten added lines matched the scanner. Host Node version debt and
  experimental loader warning remain. Browser/AI E2E do not apply to this isolated component.
- No deployment applied. Running Mode A web, AI and Redis are healthy with zero restarts;
  public health, intake, vault and internal AI health returned 200; Redis PING passed.
  Only loopback 3000 is published. Mock inference; owner acceptance remains pending.

T-024C is `READY` with `prompts/task-024C.md`. The full T-024 acceptance gate is unchanged.

#### T-024C — RV-072 and Manager gate

**2026-12-17, working tree at `28d501e`: T-024C is `BLOCKED`.** Independent
[`RV-072`](reports/reviews/RV-072.md) returned **PASS**. The Manager reproduced the passing
suites but found two acceptance gaps in bounded scan progress. The independent verdict stands
as reported; it does not close the Manager gate.

| Finding | Status | Evidence |
|---|---|---|
| MG-072-001 (AC-4; RV70-SUG-002) | Open → T-024C1 | `_CLEANUP_LUA` initializes its cursor at the stream head on each call and returns no continuation. A full budget of older live entries prevents subsequent calls from reaching eligible entries beyond that page. |
| MG-072-002 (AC-2) | Open → T-024C1 | `RedisWorkerStore.auto_claim` passes `0-0` every time and ignores Redis's returned cursor, even when the current page finds no reclaimable work. Subsequent calls are not guaranteed to reach later eligible pending entries. |

Manager gates: 430 mounted AI tests, Ruff, mypy (68 source files), contract drift, structure,
diff, tree and explicit secret scans, CI fixtures 54/54, and offline subset passed. Isolated
Redis 7.2.17 tests passed (10 admission + 7 worker) on an internal network with no published
ports and persistence disabled. Invocation-owned test resources were removed. The existing
tests do not establish progress across multiple bounded pages; both regressions are required.
Observed stub-only processing: 20-sample median 2.326 ms, range 1.910–2.729 ms; no production
performance or model-quality claim.

No deployment applies. Existing Mode A still returns 200 on `/health`, `/intake`, and `/vault`;
web/AI/Redis are healthy with only the loopback web port published. Owner acceptance remains
pending. T-024C1 is `READY` (`prompts/fix-T-024C-01.md`); T-024 waits for worker re-review and
Manager verification.

#### T-024C/T-024C1 — RV-073 and Manager final gate

**2026-12-17, working tree at `28d501e`: T-024C and T-024C1 are `VERIFIED`.**
[`RV-073`](reports/reviews/RV-073.md) independently passed both tasks. The Manager confirmed
that cleanup and reclaim carry a validated cursor across calls, including empty pages, and
wrap at the end. MG-072-001, MG-072-002 and the carried RV70-SUG-002 cleanup requirement are
resolved. Cursor state is per instance; restart starts a new bounded pass.

- Mounted-source AI: 432 passed; Ruff and mypy passed (68 source files). Contract drift,
  structure, diff, tree and explicit secret scans, CI fixtures 54/54 and offline CI passed.
- Isolated Redis 7.2.17: 19 passed (10 admission and nine worker), including the two new
  multi-page regressions. Internal network, no published ports, persistence disabled. The
  first harness invocation checked readiness too early and ran no tests; the subsequent
  invocation waited for `PING`. Both invocations' temporary resources were removed.
  The 20-sample stub median was 10.695 ms (range 3.535–27.113 ms), an isolated observation.
- No deployment applied. Existing Mode A passed Compose validation and `/health`, `/intake`,
  `/vault` checks. No active model or new user-facing behavior. Owner acceptance remains pending.

T-024 is `READY`. Use the existing updated `prompts/task-024.md` for private API, worker wiring
and the integrated runtime/deployment gate.

#### T-024 — RV-074 and Manager decision

**2026-12-17, working tree at `28d501e`: T-024 is `BLOCKED`.** Independent
[`RV-074`](reports/reviews/RV-074.md) returned **PASS**; the verdict and existing passing evidence
are preserved. The Manager gate does not accept the active Redis client lifecycle or the
incomplete independent Chromium repeat evidence.

| Finding | Manager disposition |
|---|---|
| RV74-SUG-002 | Blocking → T-024D. `trpc/init.ts` supplies a provider that constructs a client on every limiter consume; `rate-limit/limiter.ts` connects it but does not reuse or close it. This is on the active Redis-backed session path. No load or exhaustion test was run against the deployed stack. |
| RV74-SUG-001 | Required → T-024D. The unscoped vault status locator caused a documented cold-start failure. RV-074 independently recorded only 3 of the 10 required consecutive Chromium runs; the Coder's 10-run sequence is separate evidence. Require a cold-start regression and the complete independent repeat gate. |

The Manager ran the mounted AI suite (444 passed), Ruff/mypy (71 source files), contract drift,
structure, CI fixtures (54/54) and the offline subset; all passed.
Diff check and tree secret scan passed. The explicit scan flagged three existing allowlisted
lines, all unchanged at HEAD; none of the changed lines in those three files matched the
scanner. The Manager's full acceptance suite and deployment smoke were **NOT RUN** after
identifying the blockers. The current Coder-deployed Mode A images were inspected without
rebuilding: web/AI/Redis healthy, worker running, zero restarts across all four services, only
loopback 3000 exposed, mock provider, `/health`, `/intake`, `/vault` and internal AI health 200,
and authenticated Redis PING passed. Both Compose configs validated quietly. These checks do
not claim a new signed job lifecycle run or owner acceptance.

T-024D is `READY` with `prompts/fix-T-024-01.md`. T-025/T-026/T-027 still require verified T-024.

#### T-024/T-024D — Independent re-review intake

[`RV-075`](reports/reviews/RV-075.md) returned **PASS** for T-024D. It independently verified
the bounded limiter connection lifecycle and ten complete Chromium runs after the vault
locator fix. The original RV-074 report remains unchanged. RV-075 explicitly did not repeat
the signed lifecycle on the owner stack or the Mode B teardown; those are separate Manager
deployment checks.

The Manager verified that the owner's running web and AI/worker image IDs match the Coder's
reported deployment. The same cached image IDs passed a separate no-port Mode A smoke using
synthetic configuration: session creation 200, signed submit and replay 202 against the same
job, worker success, stub result 200 with zero model calls, and web-triggered signed purge
200, followed by status 404 and deletion of the job keys. All invocation-owned containers
were removed. The owner's signing configuration was not read or changed.

Mode A and Mode B configurations validated quietly. An isolated, non-started Mode B
Compose project created four containers and four networks including the host-inference
bridge; overlay-aware teardown removed all of them without a volume-removal flag.
The owner stack was not recreated.

**Manager final gate (2026-12-17, working tree at `28d501e`): T-024 and T-024D are `VERIFIED`.**
RV74-SUG-001 and RV74-SUG-002 are resolved. RV-075's ten independent Chromium passes and the
Coder's cold-cache regression are corroborated by the Manager's ten-run gate. Limiter
connection reuse, failure recovery and cleanup passed both deterministic and real-Redis checks.

- Five web unit runs passed, each 252 tests in 37 files. Web typecheck and lint passed;
  ten full Chromium runs each passed 28 cases (31.1–34.1 s), ten separate external
  artifact directories, zero failure traces; final web build passed and `next-env.d.ts`
  was unchanged. Evidence: `Temp\opencode\manager-t024d-20261217-130332`.
- Mounted AI suite 444 passed; Ruff and mypy passed (71 files). Isolated Redis 7.2.17:
  21 AI admission/worker/API tests plus two limiter driver tests, all passed. The network
  was internal, portless and non-persistent; invocation-owned resources were removed.
- Contract drift, build/typecheck and seven tests passed; encryption typecheck and 54 tests,
  structure, diff, scans, CI fixtures 54/54 and offline subset passed. The three existing
  explicit-path allowlist matches were byte-identical to HEAD and none of their added lines
  matched the scanner. Host Node version and the existing Starlette warning remain debt.
- The inspected owner stack has web/AI/Redis healthy and worker running, all zero restarts,
  only loopback 3000 published. `/health`, `/intake`, `/vault`, and internal AI health
  returned 200; authenticated Redis PING passed. The independent same-image smoke above
  supplies runtime verification without accessing the owner's credentials. No redeployment
  was needed. Owner acceptance, real-model inference, and production ingress were not claimed.

T-025 is `READY` (`prompts/task-025.md`). T-026's prerequisite statuses are satisfied, but
its scoped evaluation gate is still needed; T-027 waits for T-025.

#### T-025 — RV-076 and Manager decision

**2026-12-17, working tree at `f2d7402`: T-025 is `BLOCKED`.**
[`RV-076`](reports/reviews/RV-076.md) independently returned **FAIL**. Its first cold Chromium
run failed (27 passed, one failed); a warm repeat passed 28 but did not satisfy the mandatory
ten-consecutive-run gate. The documented 60-second health-response wait in `home.spec.ts`
is inside a default 30-second test budget.

| Finding | Manager disposition |
|---|---|
| RV76-SF-001 | Open → T-025A. Prove cold readiness in the full suite without weakening the actual browser health assertion. |
| RV41-SUG-002 and RV41-SUG-003 | RV-076 confirmed typed outages and shared mutation guard; preserve the regressions during T-025A. |
| Signed web-to-AI workflow | Coder-reported pass; independent workflow run and deployment smoke were not run by RV-076. Require an isolated same-image run without operator credentials for re-review. |

The Manager reran the web unit suite (294 passed) and offline subset (5/5). The full final
gate was not rerun on the known failing tree. Existing Coder-deployed Mode A web image
`9563bccef103…` remains running with healthy web/AI/Redis and private worker, zero restarts,
only loopback port 3000, and mock inference. Compose config, public route health, internal
AI health, and authenticated Redis PING passed. No rebuild or redeployment; owner acceptance
is pending. T-025A is `READY` with `prompts/fix-T-025-01.md`; T-027/T-028 stay gated.

#### T-025/T-025A — RV-077 and Manager follow-up

**2026-12-17, working tree at `f2d7402`:** [`RV-077`](reports/reviews/RV-077.md) returned
**PASS** and independently reproduced ten complete Chromium runs starting cold (28 passed
per run; first run 38.8 s). RV76-SF-001 is resolved: the two affected tests retain the 60 s
response wait and original assertions with a 90 s enclosing timeout. The historical
RV-076 failure remains recorded.

The Manager ran the existing public tRPC-to-signed-AI runner on isolated copies of the
running Mode A images (web `9563bccef103…`, AI/worker `dc87b020688c…`, Redis `8ee762cfc4d7…`).
One workflow passed: creation, queued cancellation, exact replay, changed-input conflict,
terminal stub result, 429 with a 30 s retry hint and two charged admissions, and purge
with zero remaining job/session/admission/idempotency keys and post-purge denial.
The internal network had no published ports or Redis persistence; no containers or
networks remained. Real-model quality is inapplicable to this stub.

RV-077 explicitly records the independent signed workflow as **NOT RUN**. The Manager's
successful deployment check does not replace reviewer execution of that required workflow
gate. T-025 remains `BLOCKED`; T-025A moves to `IN_REVIEW` pending
[`prompts/review-T-025A.md`](prompts/review-T-025A.md). No downstream promotion or
redeployment. The existing Mode A stack passed Compose configuration, public and
internal HTTP health, and Redis PING, with only loopback port 3000 exposed, mock
inference, and zero restarts. Owner acceptance is pending.

**Manager regression gate completed:** Five web unit runs passed (294 tests each), along
with typecheck and lint. Ten Chromium runs passed (28 cases each, 30.4–59.7 s), with ten
separate external artifact directories. RV-077 provides the independently verified cold
start. The final web build passed and `apps/web/next-env.d.ts` was unchanged afterward.
The AI suite passed 444 tests; Ruff and mypy passed. Contract drift, build, typecheck and
seven tests passed, as did encryption typecheck and 54 tests, structure, CI fixtures
(54/54), offline CI (5/5), diff, and secret scans. Artifacts:
`Temp\opencode\manager-t025a-20261217-155459`. The independent signed workflow check
remains open; task states are unchanged.

#### T-025/T-025A — RV-078 and final Manager acceptance

**2026-12-17, working tree at `f2d7402`: T-025 and T-025A are `VERIFIED`.**
[`RV-078`](reports/reviews/RV-078.md) returned **PASS** and closed the independent workflow
check left unrun in RV-077. The isolated runner passed signed admission, replay without
double charge, cancellation, worker result, 429/30 s retry, and purge/key cleanup with
denied subsequent access. The first run used default quota configuration and did not
exercise the intended rejection; the synthetic two-job limit produced the required 429.
The review prompt now explicitly documents that fixture setting (RV78-SUG-001 resolved).
No real model was called.

No implementation paths changed after the completed Manager gate above. A fresh web
unit run passed 294 tests, and offline CI passed all five checks. Both Compose
configurations validated quietly. The inspected deployment retained the same web, AI,
worker and Redis image IDs; the public routes and internal AI health returned 200,
Redis PING succeeded, and all restart counts were zero. Mock inference and loopback-only
publishing were confirmed. No rebuild or redeployment; owner acceptance remains pending.

**MG-078-001 (open, T-028 activation):** The existing session service reports `partial` but
clears the original session cookie. The next cookie-less `session.delete` has no binding to
purge and can return `deleted`; it does not acknowledge cleanup of the original session.
This is a gap in the retry required by ARCHITECTURE §5.4 and PRIVACY §7.1, outside the
T-025 job RPC and test-only T-025A scope. Keep T-028 blocked pending a Manager-approved
design that preserves revocation and does not falsely report purge completion. T-027
is ready to verify the cleanup lifecycle and the initial partial response independently.

### 8.5 Verified tasks

| Task | Verified by | Date | Basis |
|---|---|---|---|
| T-025 | Manager, after RV-077 and RV-078 PASS | 2026-12-17 | Public job RPC/polling, independent signed mock workflow, full Manager regression and local runtime acceptance. |
| T-025A | Manager, after RV-077 and RV-078 PASS | 2026-12-17 | Independent cold ten-run Chromium gate, corroborating Manager runs, and independent signed workflow supplement. |
| T-024 | Manager, after RV-074 and RV-075 PASS | 2026-12-17 | Integrated runtime, scoped corrections, signed same-image mock lifecycle/purge, and final Manager gates passed. |
| T-024D | Manager, after RV-075 PASS | 2026-12-17 | Bounded limiter lifecycle, 5 × 252 web, 10 × 28 Chromium, 444 AI, 23 real-Redis tests, and repository gates passed. |
| T-024C | Manager, after RV-073 PASS | 2026-12-17 | Worker lifecycle and stream-cleanup scope accepted after T-024C1; integrated runtime remains T-024. |
| T-024C1 | Manager, after RV-073 PASS | 2026-12-17 | Bounded continuation, 432 mounted AI tests, 19 isolated Redis tests, lint/types, and CI/contract/scan gates passed. |
| T-024B | Manager, after RV-071 PASS | 2026-12-17 | D-046 admission/staging storage gate passed after T-024B1, including both isolated real-Redis suites. |
| T-024B1 | Manager, after RV-071 PASS | 2026-12-17 | Privacy, atomicity, identity/retention and purge/parity evidence; five × 234 web, 416 AI, 16 real-Redis cases and repository gates passed. |
| T-024A | Manager, after RV-069 PASS | 2026-12-16 | Contracts and bounded settings accepted after the test-image and wire-contract corrections; full component gate passed. |
| T-024A1 | Manager, after RV-069 PASS | 2026-12-16 | Current-source test build, 402 in-image and mounted tests, schema parity, seven contract tests, lint/type checks, scans, 54 CI fixtures, and offline subset passed. |
| T-010 | Manager, after RV-066 and RV-067 PASS | 2026-12-16 | Final regression and Mode A deployment checks passed on `28d501e` after T-010A corrected both blockers. |
| T-010A | Manager, after RV-067 PASS | 2026-12-16 | 5 × 226 unit, 10 × 28 browser, final build, encryption 54, CI fixtures 54/54, offline subset, and deployment gate on `28d501e`. |
| T-001 | Manager, after RV-001 PASS | 2026-12-13 | Independent review + Manager final gate |
| T-002 | Manager, after RV-007 PASS | 2026-12-13 | Independent review + Manager final gate (lint, typecheck, 6 Vitest tests, build, five consecutive E2E runs 5/5, structure verifier exit 0) |
| T-002A | Manager, after RV-003 PASS | 2026-12-13 | Independent review + Manager final gate (harness 9/9, verifier exit 0 twice, `pnpm run verify:structure` exit 0) |
| T-003 | Manager, after RV-004 PASS | 2026-12-13 | Independent review + Manager final gate (21 Pytest tests in container, runtime health/readiness, uid 10001, loopback-only, fail-fast sentinel absent, structure verifier exit 0) |
| T-002B | Manager, after RV-006 PASS | 2026-12-13 | Independent review + Manager final gate (five consecutive `test:e2e` runs 5/5, `pnpm run verify:structure` exit 0) |
| T-004B | Manager, after RV-010 PASS | 2026-12-13 | Independent review + Manager final gate (web test/lint/typecheck/build exit 0, AI container 57 tests, structure verifier exit 0) |
| T-020 | Manager, after RV-011 PASS | 2026-12-13 | Independent review + Manager final gate (Vitest 48 passed, Playwright 13 passed, lint/typecheck/build exit 0, structure verifier exit 0) |
| T-007B | Manager, after RV-014 PASS | 2026-12-14 | Independent review + Manager final gate (contracts 6 tests/typecheck/build exit 0, drift check exit 0, AI container 69 tests, web 48 tests, structure verifier exit 0) |
| T-007 | Manager, after RV-015 PASS | 2026-12-14 | Independent review + Manager final gate (AI container 69 tests, contracts test/typecheck/build exit 0, drift check exit 0, web 48 tests, structure verifier exit 0) |
| T-013 | Manager, after RV-016 PASS | 2026-12-14 | Independent review + Manager final gate (validator `VALIDATION OK`, mounted dataset Pytest 13 passed, structure verifier exit 0) |
| T-013A1 | Manager, after RV-018 PASS | 2026-12-14 | Independent review + Manager final gate (validator `VALIDATION OK`, mounted evaluator suite 33 passed, Ruff/mypy exit 0, structure verifier exit 0) |
| T-014 | Manager, after RV-019 PASS | 2026-12-14 | Independent review + Manager final gate (AI container 107 passed + 1 skipped, Ruff/mypy exit 0, structure verifier exit 0) |
| T-007A | Manager, after RV-015 | 2026-12-14 | Completed via T-007B; T-007 final re-review PASS |
| T-013A | Manager, after RV-020 PASS | 2026-12-14 | Independent review + Manager final gate (validator OK, evaluator 33 passed, Ruff/mypy exit 0, AI suite 107+1, structure exit 0) |
| T-013D1 | Manager, after RV-033 PASS | 2026-12-14 | Independent review + Manager final gate (validator OK, mounted suite 115 passed, Ruff/mypy exit 0, AI suite 210+1, structure exit 0) |
| T-015A | Manager, after RV-023 PASS | 2026-12-14 | Independent review + Manager final gate (mounted suite 97 passed, CLI --ci exit 0, Ruff/mypy exit 0, structure exit 0) |
| T-015 | Manager, after RV-034 PASS | 2026-12-14 | Independent review + Manager final gate (mounted suite 115 passed, CLI --ci exit 0, Ruff/mypy exit 0, AI suite 210+1, structure exit 0) |
| T-016 | Manager, after RV-024 PASS | 2026-12-14 | Independent review + Manager final gate (AI container 123 passed + 1 skipped, Ruff/mypy exit 0, structure exit 0) |
| T-019 | Manager, after RV-027 PASS | 2026-12-14 | Independent review + Manager final gate (AI suite 155+1, Ruff/mypy exit 0, drift check exit 0, contracts exit 0, structure exit 0) |
| T-019A | Manager, after RV-026 PASS | 2026-12-14 | Independent review + Manager final gate (AI suite 155+1, Ruff/mypy exit 0, drift check exit 0, contracts exit 0, structure exit 0) |
| T-021 | Manager, after RV-028 PASS | 2026-12-14 | Independent review + Manager final gate (AI suite 176+1, Ruff/mypy exit 0, drift check exit 0, contracts exit 0, structure exit 0) |
| T-022 | Manager, after RV-030 PASS | 2026-12-14 | Independent review + Manager final gate (AI suite 199+1, Ruff/mypy exit 0, drift check exit 0, contracts exit 0, structure exit 0) |
| T-022A | Manager, after RV-030 PASS | 2026-12-14 | Completed the T-022 deliverable; combined re-review PASS |
| T-023 | Manager, after RV-031 PASS | 2026-12-14 | Independent review + Manager final gate (AI suite 210+1, Ruff/mypy exit 0, structure exit 0) |
| T-004 | Manager, after RV-037 PASS | 2026-12-14 | Independent review + Manager final gate (web 48 tests/lint/typecheck/build, AI suite 210+1, structure exit 0); Node 22 / PS 7 NOT RUN debt |
| T-004A | Manager, after RV-037 PASS | 2026-12-14 | Completed via T-004B; T-004 final re-review PASS |
| T-013B | Manager, after RV-035 PASS | 2026-12-14 | Independent review + Manager final gate (mounted suite 115 passed, workflow CLI 16/16, Ruff/mypy exit 0, AI suite 210+1, structure exit 0) |
| T-013D | Manager, after RV-036 PASS | 2026-12-14 | Independent review + Manager final gate (validator OK, mounted suite 115 passed, adversarial CLI 15/15 with zero-tolerance 0, Ruff/mypy exit 0, AI suite 210+1, structure exit 0) |
| T-005A | Manager, after RV-039 PASS | 2026-12-14 | Independent review + Manager final gate (plain/mock/ollama/vllm configs exit 0, plain stack healthy, web+AI health 200, Redis uid 999/`redis`, auth PONG/NOAUTH, save empty, appendonly no, 128 MB cap, `/data`+`/tmp` tmpfs, restart healthy, logs clean, teardown clean, web 48 tests + lint/typecheck/build, AI suite 210+1, Ruff/mypy exit 0, structure exit 0) |
| T-005 | Manager, after RV-040 PASS | 2026-12-14 | Independent review + Manager final gate (plain/mock/ollama/vLLM configs exit 0, base stack healthy by default, one loopback port, web+AI health 200, Redis uid 999/`redis` with auth/no-persistence/cap/tmpfs, restart + logs + teardown clean, web 48 tests/lint/typecheck/build, AI suite 210+1, Ruff/mypy exit 0, `STRUCTURE OK`) |
| T-008 | Manager, after RV-041 PASS | 2026-12-14 | Independent review + Manager final gate (web 12 files/84 tests, lint/typecheck/build exit 0 with no secrets and no Redis, AI suite 210+1, Ruff/mypy exit 0, `STRUCTURE OK`); 3 suggestions carried into T-024/T-025 |
| T-009 | Manager, after RV-042 PASS | 2026-12-14 | Independent review + Manager final gate (image rebuilt with `redis==6.4.0`, AI 232+1 from image and mounted source, Ruff/mypy exit 0, web 97 tests/lint/typecheck/build, `STRUCTURE OK`, vector recomputed); 2 suggestions carried into T-024 |
| T-011A | Manager, after RV-044 PASS | 2026-12-14 | Independent review + Manager final gate (AI 285+1 mounted, storage suite 53 passed, Ruff/mypy exit 0, web 97 tests/lint/typecheck/build, `STRUCTURE OK`); probes re-run: exhaustion false, drain true, key-budget false, grace preserve/delete, TTL typing correct |
| T-011 | Manager, after RV-045 PASS | 2026-12-14 | Independent review + Manager final gate (AI 285+1 mounted, Ruff/mypy exit 0, validator `VALIDATION OK`, web 97 tests/lint/typecheck/build, `STRUCTURE OK`) |
| T-018 | Manager, after RV-049 PASS | 2026-12-14 | Independent review + Manager final gate (prompt modules 28 passed, AI 344+1, Ruff/mypy exit 0, `STRUCTURE OK`); probe: released v1.0.0 hash, lock OK, guard typed, default 1.1.0 assembly |
| T-018A | Manager, after RV-049 PASS | 2026-12-14 | Completed via T-018B; RV-047 findings re-verified in RV-048 and closed by the final re-review |
| T-018B | Manager, after RV-049 PASS | 2026-12-14 | Independent review + Manager final gate (released v1.0.0 restored and pinned; renderability guard verified; AI 344+1; `STRUCTURE OK`) |
| T-012 | Manager, after RV-050 PASS | 2026-12-15 | Independent review + Manager final gate (web 107 tests/lint/typecheck/build, AI 353+1, Ruff/mypy exit 0, `STRUCTURE OK`, live Mode A healthy with allowlisted JSON events and 0 restarts); 4 suggestions carried into T-024 |
| T-013C | Manager, after RV-052 PASS | 2026-12-15 | Independent review + Manager final gate (evals 132, full 366, Ruff/mypy exit 0, validator OK, CLI 5/5, `STRUCTURE OK`, contract check clean, corpus hash unchanged, 23/23 independent probes including value-free invalid-corpus exit 2); hosted CI N/A |
| T-013C1 | Manager, after RV-052 PASS | 2026-12-15 | Independent review + Manager final gate (same gate; `RV51-SF-001/002` and `RV51-SUG-001/002` independently confirmed resolved) |
| T-006 | Manager, after RV-055 PASS | 2026-12-15 | Independent review + Manager final gate (tests 54/54; standalone helpers `OK` from repo root and temp dir; seeded synthetic key absolute/relative → value-free exit 1; `id-token: write` mutation → `E_WORKFLOW_PERMISSIONS`, inline `{contents: read}` passes; full offline pipeline exit 0 with 7 pass + audit/image `not_run (offline)`; `-Only nope` exit 2; contracts up to date; `STRUCTURE OK`); hosted run/scans/YAML parse NOT RUN (T-006A) |
| T-0061 | Manager, after RV-055 PASS | 2026-12-15 | Independent review + Manager final gate (same gate; `RV53-SF-001` and `RV53-SUG-001` confirmed closed by T-0061/T-0061A) |
| T-0061A | Manager, after RV-055 PASS | 2026-12-15 | Independent review + Manager final gate (same gate; `RV54-SF-001` confirmed closed; diff is root derivation + `OK` output only; allowlist unchanged) |
| T-014A | Manager, after RV-046 PASS | 2026-12-14 | Independent review + Manager final gate (Mode A/B/C config assertions, ai-only bridge + extra_hosts, live `/api/version` 200 with 3 models and no pull, allowlist/limits probes, AI 316+1, Ruff/mypy exit 0, web 97 tests/lint/typecheck/build, `STRUCTURE OK`); 1 suggestion carried into T-024 |
| T-040 | Manager, after RV-058 PASS | 2026-12-15 | Independent review + Manager final gate on `f79afe4` (encryption typecheck exit 0 and 53 tests; tree scan `OK`; explicit scan incl. report `OK`; temp-dir scan `OK`; `tests.ps1` 54/54; offline subset exit 0 with `secrets=pass`; web 107 tests/lint/typecheck/build; contracts up to date; `STRUCTURE OK`); browser Worker/timing NOT RUN (T-042) |
| T-0401 | Manager, after RV-058 PASS | 2026-12-15 | Independent review + Manager final gate (same gate; `MG-056-001`/`RV56-SUG-001` confirmed resolved by rename + shared pre-derivation KDF validation, 14-set derive spy) |
| T-0401A | Manager, after RV-058 PASS | 2026-12-15 | Independent review + Manager final gate (same gate; `MG-057-001` confirmed resolved — report reworded, explicit report scan clean, `IMPLEMENTED` status, honest limitations) |
| T-041 | Manager, after RV-060 PASS | 2026-12-16 | Independent review + Manager final gate on the corrected tree (web 10/10 consecutive runs at 19 files/138 tests; web typecheck/lint/build exit 0; encryption typecheck exit 0 and 54 tests; tree + 3 untracked scans `OK`; `tests.ps1` 54/54; offline subset exit 0; contracts up to date; `STRUCTURE OK`); `MG-059-001` corrected by T-0411; browser E2E/timing carried into T-042 |
| T-0411 | Manager, after RV-060 PASS | 2026-12-16 | Independent review + Manager final gate (same gate; deterministic byte-level tamper test with no-op guard across all three base64 length classes; explicit `saveHeader` `create`/`rewrap`/`replace` with pre-write key verification and atomic replace; `RV59-SUG-001` closed) |
| T-0421 | Manager, after RV-062 PASS | 2026-12-16 | Independent review + Manager final gate on `59de1e8` (web unit 5/5 runs at 24 files/166 tests; typecheck/lint/build exit 0 with `/vault`; real-Chromium E2E 10/10 runs at 21 tests each with per-run artifacts outside the repo; encryption 54 tests; tree secret scan `OK`; CI fixtures 54/54; offline subset exit 0; contracts up to date; `STRUCTURE OK`; `RV61-SF-001`, `RV61-SUG-001/002` closed; T-042 remained `BLOCKED` on `RV61-BLK-001`/T-005B at that point) |
| T-005B | Manager, after RV-063 PASS | 2026-12-16 | Independent review + Manager final gate on working tree (`docker compose build web` exit 0, 16 cached steps, 0 pulls; `web`/`ai`/`redis` healthy, restart counts 0, only `127.0.0.1:3000`; `/health` 200; `/vault` 200 with heading/copy/warning + security headers; KDF/WASM/error-code assets; web→AI internal health 200; build history/web logs clean; contracts/structure/scans/CI 54/54/offline subset; deployed-container real-Chromium smoke passed; `RV63-SUG-001` accepted in-scope; `RV61-BLK-001` closed) |
| T-042 | Manager, after RV-061/RV-062/RV-063 + final gate | 2026-12-16 | All findings closed (`RV61-SF-001`/`RV61-SUG-001/002` via T-0421; `RV61-BLK-001` via T-005B); code ACs verified in RV-061 + RV-062 (unit 5/5 at 166 tests, typecheck/lint/build, real-Chromium E2E 10/10 at 21 tests); deployment gate verified in RV-063 + Manager gate (`/vault` 200 from rebuilt image, healthy stack, loopback-only port, deployed-browser smoke) |
| T-0431 | Manager, after RV-065 PASS | 2026-12-16 | Independent review + Manager final gate on `bd3ea7b` (unit 5/5 at 27 files/182 tests; typecheck/lint/build exit 0 with `/vault` and clean `next-env.d.ts`; real-Chromium E2E 10/10 consecutive full-suite runs at 28 tests each after clearing dev cache, per-run artifacts outside repo, zero failure artifacts; encryption 54; contracts/structure; tree secret scan `OK`; CI 54/54; offline subset exit 0; `RV64-SF-001` fixed test-side with hydration + worker-response waits; no retries/sleeps/skips) |
| T-043 | Manager, after RV-064/RV-065 + final gate | 2026-12-16 | RV-064 verified all ACs except the ten-run E2E gate; RV-065 closed `RV64-SF-001`; Manager gate on `bd3ea7b` reproduced 10/10 E2E; deployed Mode A build `931159502e4c…` verified healthy (`/health` 200, `/vault` 200, loopback port only) with a deployed-browser smoke (create/add/list/export bundle no plaintext/confirmed deletes/replace import; 0 console errors) |

Remaining blocked tasks: T-006A (owner must configure the private-GitHub remote; OQ-013 policy
resolved), T-013E (OQ-023 judge candidate not approved/installed; D-044 calibration direction),
T-013F (OQ-028 final thresholds after real-model baselines; D-044), and deferred Phase 6 tasks
T-053–T-057. `VERIFIED` (54) includes T-006/T-0061/T-0061A (RV-055), T-011/T-011A, T-012 (RV-050),
T-013C/T-013C1 (RV-052), T-040/T-0401/T-0401A (RV-058 + gate), T-041/T-0411 (RV-060 + gate),
T-0421 (RV-062 + gate), T-005B (RV-063 + gate; `RV61-BLK-001` closed), T-042 (RV-061/RV-062/RV-063
+ gate), T-0431 (RV-065 + gate; `RV64-SF-001` closed), T-043 (RV-064/RV-065 + gate), and the
earlier verified tasks. **Newly `READY`: T-010** (`prompts/task-010.md`; OQ-021 approved as D-042)
and **T-017** (`prompts/task-017.md`; D-043/D-044 initial local hardware/baselines). **T-010 is
selected as the next implementation task** (abuse-control blocker, unblocks T-024 and the job-runtime
chain); **T-017 is a parallel baseline/evaluation track**. **T-039A** (first-slice Resume Analyzer
result view) was created by D-045 and is `TODO` until T-028/T-029/T-030 are verified; T-039 retains
the remaining tool UIs. No task is verified this cycle (no new implementation/review); all prior
`VERIFIED` statuses are unchanged. The shortest approved path to the owner's first real-model
vertical slice is T-010 → T-024 → T-025 ∥ T-026 → T-028 → T-029 → T-030 → T-039A → real-model
baselines/threshold request. Mandatory security, privacy, and evaluation gates (T-045–T-050) remain
in force and are not deferred.

### 8.6 Review debt

| Item | Risk | Owner | Required before |
|---|---|---|---|
| Owner approval of proposed decisions | D-029 (Apache-2.0) approved in principle subject to dependency/reused-code license checks; D-027 production hosting/GPU rental/jurisdiction deferred until local benchmarks; D-042/D-043/D-044/D-045 recorded 2026-12-16; remaining: OQ-023 judge candidate, OQ-028 final thresholds after baselines, legal review with D-027 | Owner | Before release / T-013E / T-013F |
| Git initialization/hosting | Private GitHub confirmed (D-023/OQ-013 resolved 2026-12-16); local remote not yet configured by owner | Owner | Before T-006A hosted run |
| PowerShell 7 compatibility run | `scripts/verify-structure.ps1`, `scripts/test-verify-structure.ps1`, `scripts/generate-contracts.ps1`, and the new `scripts/dev.ps1` have only been exercised on Windows PowerShell 5.1. A Linux `sh` run is not PS 7 evidence. | Platform Coder | Owner authorizes native `pwsh` or a PowerShell container image |
| Verifier coverage gaps SUG-001–SUG-004 | Narrow false-negative risk in structure checks | Platform Coder | Optional hardening task |
| Secret scan covers tracked files only (`git ls-files`) | A task that adds new files can report 54/54 pre-commit, then fail the same gate once the owner commits them (seen in T-040 / `MG-056-001`); the post-commit Manager gate is the compensating control | Platform Coder | Before relying on pre-commit scans for release evidence; candidates: scan untracked non-ignored files in the "current tree" fixture or document the explicit-path procedure |
| Probabilistic/security tests signed off from a single run (MG-059-001) | RV-059 concluded "adversarial tests pass" from one web-suite run; the tamper test actually failed ~50% of the time, so single-run evidence cannot support a security claim | Tester / Manager | Required now: reviewers must repeat suites containing randomized or tamper tests (at least 5–10 runs) and report the run count; Manager gate repeats them too |
| `pnpm --filter @applysmart/web test:e2e` rewrites `apps/web/next-env.d.ts` | Playwright's `next dev` server repoints the generated imports from `./.next/types/*` to `./.next/dev/types/*`, so a green E2E run still leaves a tracked file modified and the post-review tree looks dirty (`MG-060-001`, observed 2026-12-16) | Web Coder / Platform Coder | Before any reviewer treats a clean-tree requirement as satisfied: run `pnpm --filter @applysmart/web build` (or `next typegen`) after E2E to restore the generated file, never hand-edit it; document the procedure in the E2E task prompts |
| Playwright deletes `test-results` at the start of every run | An intermittent failure cannot be attributed after the fact, so a flaky security/UX flow can be signed off as green on rerun (`RV61-SUG-001`) | Web Coder / Tester | **Resolved by T-0421** (per-run `APPLYSMART_E2E_OUTPUT` output dir outside the repo, trace retained, screenshot on failure; 10/10 Manager-gate runs with per-run dirs) |
| Docker image build context is untested by the CI subset | The offline subset never builds the web image, so adding the first workspace dependency (`@applysmart/encryption`) silently broke `docker compose build web` until deployment (`RV61-BLK-001`) | Platform Coder | Candidate for T-006A/CI: a cached, network-free `docker build` smoke stage, or a static check that every `@applysmart/*` dependency of `apps/web` is copied by `apps/web/Dockerfile` |
| T-001 verifier rejects post-install trees (RV2-BLK-001) | Blocks T-002 AC-12 and every later install/build task | Platform Coder | **Resolved by T-002A** (RV-005 confirmed AC-12 passes) |
| Web toolchain not run on pinned Node 22 | Host Node 24 may mask a Node-22-only incompatibility; the production artifact runs on Node 22, but the test/lint/build toolchain does not | Web Coder | Owner authorizes registry access for a frozen-lockfile install |
| Node 22 verification path | Use the pinned `node:22-alpine` digest, an isolated Linux-native dependency directory or Docker volume, `pnpm install --frozen-lockfile` (never reuse Windows `node_modules`, never edit the lockfile), then run web test/lint/typecheck/build. NOT YET EXECUTED; compatibility stays unverified until it runs. | Web Coder | Before closing the debt |
| RV2-SUG-001–005 | Stale README, generated `AGENTS.md`, workspace entry, unused Slot, floating Dockerfile syntax | Web Coder | Optional cleanup |
| RV3-SUG-001–002 | Missing combined pruning+secret harness case; report wording | Platform Coder | Optional cleanup |
| RV4-SUG-001 | FastAPI transitively pulls `opentelemetry-api` (no SDK/exporter); document and never add an exporter | AI Coder | T-049 |
| T-004 web half + AI config findings (RV8-BLK-001/SF-001/SF-002) | Contract enforced on one side; URL credential logging; unknown-variable mismatch | Web/AI Coder | **Resolved in T-004A** (RV-009 confirmed) |
| Web secret/URL validation + runtime fail-fast (RV9-SF-001, RV9-SUG-001) | Weak production secret validation; server runs with invalid config | Web Coder | **Resolved by T-004B** (RV-010 PASS; Manager gate) |
| Contract versioning + inliner approval (RV12-SF-001/002) | Missing `schemaVersion`; unapproved generation code | AI/Contracts Coder | **Resolved by T-007A** (RV-013 confirmed) |
| Zod version-presence test + doc overclaim (RV13-SF-001) | Envelope rule untested on the TS side | Contracts Coder | **Resolved by T-007B** (RV-014 PASS; Manager gate) |
| Verifier FP/FN swap + missing metric intervals (RV17-SF-001/002) | Gates would target the wrong failure modes; F1/proportions lack uncertainty | AI Coder | **Resolved by T-013A1** (RV-018 PASS; Manager gate) |
| Harness unsupported-rate + correctness items (RV22-SF-001, RV22-SUG-001–005) | Incomplete required metric; reproducibility/percentile/accepted-flag gaps | AI Coder | **Resolved by T-015A** (RV-034 PASS; Manager gate) |
| Evidence contract README, dedupe, ID integrity (RV25-SF-001/002, RV25-SUG-001) | Missing docs; false conflicts; unverified evidence IDs | AI Coder | **Resolved by T-019A** (RV-027 PASS; Manager gate) |
| JD deliverable incomplete + matcher defects (RV29-BLK-001, RV29-SF-001) | Unusable/unverified JD contract; false positives/negatives | AI Coder | **Resolved by T-022A** (RV-030 PASS; Manager gate) |
| Adversarial coverage + canary detection (RV32-SF-001/002) | Security gate does not prove what it claims | AI Coder | **Resolved by T-013D1** (RV-036 PASS; Manager gate) |
| Session delete skips purge when the record is absent (RV41-SUG-001) | FR-SES-004 deletion completeness once AI job data exists | Web/AI Coder | T-024 (carried requirement + delete-after-idle-expiry test) |
| Session storage outage shows a generic internal error (RV41-SUG-002) | Clients cannot distinguish a transient outage from a bug | Web Coder | T-025 (typed code + retry hint) |
| Origin check is per-procedure, not middleware (RV41-SUG-003) | A future cookie-bearing mutation could omit it | Web Coder | T-025 (shared mutation middleware + test) |
| Signer does not normalize the method (RV42-SUG-001) | A lowercase method yields a signature the verifier can never accept | AI/Web Coder | T-024 (uppercase or reject in the signer + test) |
| Exact `/internal/v1` path is not protected (RV42-SUG-002) | A route mounted at the prefix root would be unauthenticated | AI Coder | T-024 (protect the exact path + test) |
| Purge can over-claim completion (RV43-SF-001) | Deleted-data guarantee is untrustworthy when the scan budget is hit | AI Coder | **Resolved by T-011A** (RV-044 PASS; Manager gate) |
| Invalid Redis TTL reported as an outage (RV43-SUG-001) | Callers treat a caller error as retryable infrastructure failure | AI Coder | **Resolved by T-011A** (RV-044 PASS) |
| Sweeper has no grace for fresh inputs (RV43-SUG-002) | A concurrent worker could lose its input | AI Coder | **Resolved by T-011A** (RV-044 PASS; 60 s grace, fail-safe) |
| OQ-021 hashed IP buckets / rate limiting (T-010) | Rate limiting could not be completed without deciding the privacy question | **Resolved by owner 2026-12-16 (D-042)**; T-010 activated `READY`; no raw IP persistence/logging, HMAC daily-derived buckets, documented retention/rotation/trusted-proxy constraints; prompt `prompts/task-010.md` generated | — |
| Initial local evaluation hardware/model candidate | No local model candidate had been inspected; Qwen3 8B is not installed on the owner PC and no automatic download is allowed | **Resolved direction (D-043/D-044, 2026-12-16)**: use existing RTX 3060 12 GB Windows PC + native Ollama 0.40.21; `qwen2.5:7b` available; Qwen3 8B optional owner-installed initial candidate; initial candidate is not final; T-017 `READY` parallel baseline track; production hosting deferred | Owner may install Qwen3 8B manually if desired; no auto-download |
| Judge model / calibration capacity (OQ-023/OQ-025) | LLM judge cannot gate without a separate model and human calibration | **Direction (D-044, 2026-12-16):** select judge through calibration/benchmarking, prefer different family; start manageable human-reviewed calibration dataset + expansion plan; OQ-023 still open; T-013E remains `BLOCKED` until a judge candidate fits local hardware and is approved/installed | Owner/AI lead |
| Numeric thresholds (OQ-028) | Final thresholds cannot be approved before real-model baselines exist | **Direction (D-044, 2026-12-16):** establish real-model baselines first, then Manager requests owner approval; proposed §7 thresholds remain unapproved; T-013F stays `BLOCKED` | Manager requests after baselines; Owner approves |
| External repository reuse / license compatibility (D-029) | Apache-2.0 accepted in principle, but external sources (`pdf-service`, `gap-finder`, `job-apply-t3`) and dependency/model licenses need compatibility checks before copying/distribution | Owner/legal | Before any reuse/release |
| Mode B live connectivity evidence | Real-model work cannot be validated in CI; the offline suite is the only automated evidence | AI Coder | T-017/real-model tasks; owner host native Ollama must remain running; no auto-start/download |
| Mode B dev-script cleanup (RV46-SUG-001) | `dev.ps1 down` uses the base file only, so `applysmart-host-inference` can linger | Platform Coder | T-024 (with worker attachment; post-down network check) |
| AI 5xx emits no request event (RV50-SUG-001) | Failures are invisible in the only operational signal | AI Coder | T-024 (log in `finally`/exception path + test) |
| `route` label always "other" (RV50-SUG-002) | Latency metrics cannot be attributed to a route | AI Coder | T-024 (prefix classification, no path logged) |
| 400/405/422 mapped to `E_INTERNAL` (RV50-SUG-003) | Validation/method errors are mislabelled in metrics and logs | AI Coder | T-024 (extend the status→code map) |
| Correlation test rebuilt with AI logger (RV50-SUG-004) | Web-side correlation is not actually exercised | AI Coder | T-024 (assert the real web event) |
| Registry collapses prompt versions (RV47-SF-001) | Versioned lookup and "latest" are wrong once a second version exists; T-026/T-030 record versions | AI Coder | **Resolved by T-018A** (RV-048 confirmed) |
| Developer message not byte-identical (RV47-SUG-001) | The hash guarantee does not cover the rendered instruction text | AI Coder | **Resolved by T-018A** (RV-048 confirmed; schema moved to the user message, 1.1.0 + lock) |
| Confinement not asserted (RV47-SUG-002) | The control does not prove per-field content placement | AI Coder | **Resolved by T-018A** (RV-048 confirmed; invariant + tamper test) |
| Released prompt version rewritten (RV48-SF-001) | Prompt history is untrustworthy: v1.0.0 content and hash changed after release | AI Coder | **Resolved by T-018B** (RV-049 PASS; bytes restored and pinned, guard added) |
| Rejected scenario input echoed with exit 1 (RV51-SF-001) | An invalid evaluation file leaks its rejected text in a traceback and violates the documented exit-2 contract | AI Coder | **Resolved by T-013C1** (RV-052 PASS; value-free exit 2 verified) |
| Required E2E test cases missing (RV51-SF-002) | Duplicate-ID, containment, negative unsupported-claims, and unknown-tool behaviour has no regression protection | AI Coder | **Resolved by T-013C1** (RV-052 PASS; 17 e2e tests) |
| Report schema accepts malformed blocks (RV51-SUG-001) | A report without dataset identity or prompt entries still validates | AI Coder | **Resolved by T-013C1** (RV-052 PASS) |
| Un-typed adapter mode + unguarded registry lookup (RV51-SUG-002) | A registry change could abort a whole corpus run; mode is free-form | AI Coder | **Resolved by T-013C1** (RV-052 PASS) |
| Workflow lint accepts non-read permissions (RV53-SF-001) | A workflow could silently gain `id-token`/`issues` write scopes and the CI security gate would not notice | Platform Coder | **Resolved by T-0061** (RV-055 PASS; Manager gate; `E_WORKFLOW_PERMISSIONS` probes) |
| Standalone CI helpers resolve the wrong root (RV53-SUG-001) | Operators cannot run the lint/lockfile checks directly, so the gates are harder to use and audit | Platform Coder | **Resolved by T-0061/T-0061A** (RV-055 PASS; all three helpers `OK` standalone) |
| Standalone secret scan derives `scripts` as root (RV54-SF-001) | The clean tree reports three false positives and the gate cannot be run directly on the repo | Platform Coder | **Resolved by T-0061A** (RV-055 PASS; Manager gate; root derivation + 5 regression tests; allowlist unchanged) |
| Secret scan fails on the committed T-040 tree (MG-056-001) | A mandatory CI gate fails on `kdf.ts:30` (`generic_assignment`); pre-commit runs saw 54/54 because the new files were untracked (`git ls-files` scope) | Vault Coder | **Resolved by T-0401** (rename only; no allowlist or pattern change; RV-057 verified) |
| `createVault` derives before validating KDF parameters (RV56-SUG-001) | A caller can create a vault header that `validateHeader` rejects, producing an unusable vault | Vault Coder | **Resolved by T-0401** (shared validators + derive-spy tests; RV-057 verified) |
| Planning documents quoted the pre-fix literal (RV57-BLK-001) | The tracked-tree secret scan failed on two Manager-owned lines, blocking the mandatory gate | Manager | **Resolved by Manager** (reworded both lines; tree scan `OK`, 54/54, subset exit 0) |
| Implementation report quotes the pre-fix literal (MG-057-001) | Committing the report as-is would re-break the secret-scan gate; the Coder owns the report text | Vault Coder | **Resolved by T-0401A** (RV-058 PASS + Manager gate; report reworded, explicit scan incl. report `OK`, `IMPLEMENTED`) |
| `createVault` normalizes an injected `algorithm` field (RV57-SUG-001) | A caller-supplied extra field is silently accepted instead of rejected as an extra parameter | Vault Coder | **Resolved by T-041** (RV-059 verified `validateKdfParameterShape` + 15 derive-spy cases) |
| Non-Manager edit to `REVIEW.md` inside commit `f79afe4` (MG-058-001) | A reviewer wrote un-gated review-status rows and a note into a Manager-owned planning document; status authority could drift | Owner / all sessions | **Process only, no code** - Manager corrected the rows after the gate; reviewers must write only `reports/reviews/**` |
| Non-Manager edit to `REVIEW.md` inside commit `e4e9f39` (MG-058-001 recurrence) | Same process breach: a pre-gated `T-041 READY PASS` row and a "every command passes" note were committed before the Manager gate | Owner / all sessions | **Process only, no code** - Manager corrected the row/note; the post-commit gate remains the control |
| Flaky tamper test — one-char base64url mutation can be a no-op (MG-059-001) | Mandatory web suite failed 3/10 full runs; decryption legitimately succeeded because the mutated encoding decoded to identical bytes; the tamper test gave false security confidence | Web Coder | **Resolved by T-0411** (RV-060 PASS; Manager gate 10/10 runs; decoded-byte body/tag mutation across all three base64 length classes plus a no-op guard) |
| `saveHeader` can orphan older ciphertext (RV59-SUG-001) | A new header written over existing records leaves undecryptable ciphertext; passphrase change must not be mistaken for a new vault | Web Coder | **Resolved by T-0411** (explicit `create`/`rewrap`/`replace`; pre-write same-key verification; atomic replace); T-042/T-043 carry the call-site invariant |
| Non-Manager edits to `REVIEW.md` in the T-0411 cycle (MG-058-001 second recurrence) | A reviewer rewrote the `T-041` row, added a pre-gated `T-0411 (READY, PASS)` row, and wrote a pre-gate review note into a Manager-owned planning document | Owner / all sessions | **Process only, no code** - Manager corrected the rows and appended the gate decision; reviewers must write only `reports/reviews/**` |
| Owner acceptance of local Mode A deployment | Running stack is unverified by the owner; UI/UX feedback is outstanding | Owner | Before any UI task is marked accepted |
| Web production image omits workspace packages (RV61-BLK-001) | The image builder copies only `apps/web`, so any workspace dependency (`@applysmart/encryption` today) breaks `docker compose build web` and blocks deployment of features that already pass every code gate | Platform Coder | **Resolved by T-005B** (RV-063 PASS; Manager gate; Dockerfile deps/builder COPY lines + `Dockerfile.dockerignore` exclusion removal; `docker compose build web` exit 0 cached, `/vault` 200 from rebuilt image, deployed-browser smoke passed) |
| Dockerfile-specific ignore file scope interpretation (RV63-SUG-001) | The prompt named `.dockerignore`, but the effective file is `apps/web/Dockerfile.dockerignore`; the reviewer flagged the mismatch for Manager confirmation | Manager | **Accepted in-scope** (2026-12-16): the Dockerfile-specific ignore file is the effective file Docker applies, and removing the single `packages/encryption` exclusion was necessary/minimal for the authorized COPY lines; no follow-up required |
| Non-Manager edits to `REVIEW.md` in the T-005B/RV-063 cycle (MG-058-001 fifth recurrence) | A non-Manager session replaced the `T-042` row with a self-contradictory `BLOCKED | PASS` row, set `T-005B` to `READY | PASS`, and inserted a pre-gate `T-005B review note (RV-063)` before any Manager decision (working tree, uncommitted at review time) | Owner / all sessions | **Process only, no code** — Manager re-verified the rows against its own gate, corrected them to `VERIFIED`, and appended the Manager decision; reviewers must write only `reports/reviews/**` |
| Intake E2E keyboard test races 5 s live-region assertion (RV64-SF-001) | The mandatory ten-consecutive E2E gate is not reproducible: the pre-existing `intake.spec.ts` keyboard test leaves `[aria-live="polite"]` empty past its 5 s assertion during a cold-compile/hydration race; blocks T-043 acceptance even though all vault flows pass | Web Coder / Tester | **Resolved by T-0431** (RV-065 PASS; Manager gate on `bd3ea7b`: hydration-ready + concrete `pdf.worker` response waits, original assertion preserved and strengthened, 10/10 full-suite E2E runs green at 28 tests each with per-run artifacts) |
| Non-Manager edits to `REVIEW.md` in the T-043/RV-064 cycle (MG-058-001 sixth recurrence) | A non-Manager session added a `T-043 | READY | Independent QA | FAIL` row and a pre-gate `T-043 review note (RV-064)` to this Manager-owned file (working tree, uncommitted at review time) | Owner / all sessions | **Process only, no code** - Manager corrected the rows (`BLOCKED` + `T-0431 READY`) and appended the Manager decision; reviewers must write only `reports/reviews/**` |
| Non-Manager edits to `REVIEW.md` in the T-0431/RV-065 cycle (MG-058-001 seventh recurrence) | Commit `bd3ea7b` includes a non-Manager edit to this Manager-owned file: the `T-043` row was set to a self-contradictory `BLOCKED | Independent QA | PASS` row, the `T-0431` row to `READY | PASS`, and a pre-gate `T-0431 review note (RV-065)` was inserted before any Manager decision | Owner / all sessions | **Process only, no code** - Manager re-verified every row against its own gate, corrected them to `VERIFIED`, and appended the Manager decision; reviewers must write only `reports/reviews/**` |
| Repeated non-Manager ownership breaches (`MG-058-001`) | Coding/review sessions repeatedly edited `REVIEW.md`/task statuses or planning text, causing un-gated status rows and pre-gate review notes | Owner / all sessions | **Process correction applied 2026-12-16:** `AGENTS.md` §2/§3.9/§4 and `prompts/manager-cycle.md`, `coder-cycle.md`, `reviewer-cycle.md` updated so the Manager exclusively owns `NOTES.md`, `REVIEW.md`, task statuses, and planning decisions; Coder writes implementation files/reports; Reviewer writes only `reports/reviews/**`; Manager consolidates findings; no self-verification; review history preserved. Owner direction takes precedence over older reusable prompts. |
| Auto-lock leaves passphrase fields populated (RV61-SF-001) | A phrase typed before idle/pagehide auto-lock reappears in the inputs after re-unlock; UI state leaks into the next session | Web Coder | **Resolved by T-0421** (status-keyed `unlocked -> locked` effect clears all passphrase fields; unit + browser tests; RV-062 PASS, Manager gate `59de1e8`) |
| Post-persist/post-unlock errors are mislabelled (RV61-SUG-002) | A created-but-unloadable vault reports "Nothing was saved" and zeroizes a valid key; a correct unlock with a broken summary reports "Incorrect passphrase" | Web Coder | **Resolved by T-0421** (persist/summary phase split with honest notices, precise `E_VAULT_BAD_PASSPHRASE`/`E_VAULT_FORMAT` mapping, five tests; RV-062 PASS, Manager gate `59de1e8`) |
| E2E failures cannot be attributed (RV61-SUG-001) | Playwright clears `test-results` per run, so the reviewer saw 2 failures in 3 runs and 9 consecutive passes afterwards with no failing test name — a determinism claim that cannot be audited | Web Coder | **Resolved by T-0421** (per-run output dir outside the repo; cold-start home-spec race attributed and fixed via health-response wait; 10/10 Manager-gate runs at 21 tests) |
| Non-Manager edits to `REVIEW.md` in the T-0421 cycle (MG-058-001 fourth recurrence) | Commit `59de1e8` (owner commit) includes a non-Manager edit to this Manager-owned file: the `T-0421` row was set to `READY | Independent QA | PASS` and a pre-gate `T-0421 review note (RV-062)` was inserted before the Manager decision; the same commit is mislabeled "Implement T-005B…" although T-005B is not implemented | Owner / all sessions | **Process only, no code** — Manager re-verified the row against its own gate, corrected it to `VERIFIED` with a Manager decision, and re-confirmed T-005B is still `READY`; reviewers must write only `reports/reviews/**`; trust file contents/diffs over commit titles |
| Compose default profile + Redis root (RV38-SF-001/002) | `docker compose up` does not start `web`; Redis runs as root contrary to documented hardening | Platform Coder | **Resolved by T-005A** (RV-039 PASS; Manager gate) |
| Ollama stub image unpinned (RV38-SUG-001) | `image: ollama/ollama` is a floating reference for a declared stub | Platform Coder | When registry access is authorized (T-017 / D-009) |
| RV12-SUG-001–004 | Fixtures location (accepted), report wording, doc/field mismatch, image freshness | AI/Contracts Coder | **Resolved by T-007A** (RV-013 confirmed; SUG-001 accepted) |
| E2E determinism (RV5-SF-001) | Required Playwright command was flaky and blocked T-002 verification | Web Coder | **Resolved by T-002B** (RV-006 PASS; Manager gate 5/5 ×5) |
| Target hardware/engine benchmark | Unmeasured performance model | Owner/AI lead | T-017 |
| Legal/privacy review | Retention/jurisdiction uncertainty | Owner/legal | T-008/T-011/T-050 |
| External repository license audit | Copyright/reuse risk | Owner/legal | Any reuse |
| Independent planning review | Blind spots in this plan | Owner/independent | Implementation start |
| Judge model and calibration capacity | Uncalibrated semantic metrics | Owner/AI lead | T-013E |
| Evaluation hardware and run frequency | Real-model gate cannot execute | Owner | T-017/T-048 |
| Approved thresholds and tolerances | Gate cannot be enforced honestly | Owner | T-013F and AI gates |
| Human annotation capacity | Gold labels and judge calibration incomplete | Owner | T-013/T-013E |

### 8.7 Owner decision packet (2026-12-13)

The owner reviewed the proposed decisions and recorded the outcome in `DECISIONS.md`:

| Decision | Outcome |
|---|---|
| D-003, D-004, D-005, D-007 | Approved |
| D-008 | Approved as modified: structured + BM25 baseline; semantic embeddings evaluated by an A–E retrieval ablation; no permanent vector DB; job-scoped in-memory vectors |
| D-009 | Approved as modified: provider abstraction; mock + Ollama first; vLLM deferred; candidate models/embeddings/judge named; one primary runtime model |
| D-010 | Architecture approved; KDF parameters and library validated at implementation |
| D-017 | Development defaults approved; production legal review pending |
| D-023 | Design approved: private GitHub repo; owner configures remote and commits |
| D-027 | Deferred until after local benchmarking |
| D-029 | Apache-2.0 recommended; pending owner confirmation |
| D-036 | Registry design approved; numeric thresholds still need approval (OQ-028) |

Effects: T-020 became `READY` (D-007, T-002 verified). T-024, T-026, T-032, T-038, and T-040 moved from
`BLOCKED` to `TODO` (decision resolved; other dependencies remain). T-017, T-013E, and T-013F remain
blocked by hardware, judge, annotation, and threshold decisions. This is a planning review, not an
independent implementation review; no task was verified by it.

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
