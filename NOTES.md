# NOTES.md — ApplySmart Task Board

**Status:** ACTIVE — see `DECISIONS.md` D-042–D-046; only tasks marked `READY` are authorized
**Version:** 0.2.0
**Date:** 2026-12-16
**Owner:** Manager
**Related:** `AGENTS.md`, `SPEC.md`, `EVALS.md`, `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `REVIEW.md`

---

## 1. How to use this board

1. Read `AGENTS.md`, `EVALS.md`, and the task's prompt.
2. Confirm the task is `READY` and every dependency is `VERIFIED`.
3. Confirm every decision the task depends on is `Accepted` in `DECISIONS.md`.
4. For AI tasks, confirm the evaluation gate, baseline, thresholds, budgets, and regression tolerance
   are defined and approved.
5. Work only within the task's **Allowed paths**.
6. Run the required fast evaluations and any required real-model evaluations.
7. Write `reports/implementation/T-xxx.md` with measured results and failures.
8. Stop. The Tester reviews independently; the Manager updates the status.

Only the Manager edits this file. A Coder's report may recommend `IMPLEMENTED` or `BLOCKED`, but the
board remains unchanged until the Manager records it.

### Status summary (current)

| Status | Count |
|---|---:|
| `READY` | 2 |
| `TODO` | 22 |
| `BLOCKED` | 9 |
| `IN_PROGRESS` | 0 |
| `IMPLEMENTED` | 0 |
| `IN_REVIEW` | 0 |
| `VERIFIED` | 66 |
| **Total** | **99** |

### Phase summary

| Phase | Tasks | Focus |
|---|---|---|
| 0 — Foundations | T-001–T-012 + T-002A + T-002B (14) | Repository, web/AI bootstrap, verifier revision, E2E determinism, config, Compose, CI, contracts, sessions, internal auth, limits, cleanup, observability |
| 1 — Contracts, evaluation, inference | T-013–T-019 + T-013A–T-013F (13) | Dataset governance, component/workflow/E2E/adversarial/judge/regression suites, provider abstraction, harness, structured outputs, benchmark and A–E ablation, prompts, evidence model |
| 2 — Intake and job runtime | T-020–T-029 plus T-024A/A1/B/B1/C/C1/D and T-025A (18) | PDF extraction, resume/JD schemas, redaction, queue/worker, polling, LangGraph wrapper, cleanup, UI shell |
| 3 — Core tools | T-030–T-039 + T-039A (11) | Resume/JD analyzers, retrieval, Gap Finder, Questionnaire, Resume Creator, verifier, Cover Letter, PDF, first-slice result view, remaining tool UI |
| 4 — Vault | T-040–T-045 (6) | Crypto core, storage, lifecycle UI, import/export/deletion, tool integration, XSS/CSP hardening |
| 5 — Hardening and release | T-046–T-052 (7) | Security suite, privacy audit, benchmarks, release gate, deployment, readiness, closure |
| 6 — Deferred Phase 2/3 | T-053–T-057 (5) | OAuth/Gmail, tracker, GitHub, career assistant — not authorized |

### Critical path

**Milestone (owner priority 2026-12-16, D-045):** first complete real-model vertical slice —
resume upload → local PDF extraction → anonymous session → rate-limited AI job submission → native
Ollama inference → structured resume analysis → evidence validation → component evaluation → AI
end-to-end evaluation → result display.

```text
Already verified foundations: T-008/T-009 sessions+internal auth, T-014/T-014A providers+native Ollama,
T-019 verifier, T-020 PDF extraction, T-021/T-023 schemas+redaction, T-013A/T-013C evaluation suites/harness,
T-011/T-011A storage/cleanup.

 T-010A and T-010 (VERIFIED; rate limits, ingress and key handling)
   → T-024A/T-024A1 (VERIFIED; contracts/config and reproducible AI test image)
    → T-024B/T-024B1 (VERIFIED; atomic admission)
    → T-024C/T-024C1 (VERIFIED; worker lifecycle and bounded scan progress)
    → T-024/T-024D (VERIFIED; private job API, worker and Mode A)
    → T-025/T-025A (VERIFIED; public job RPC, polling and cold Chromium)
     ∥ T-026 (LangGraph runtime wrapper; evaluation gate still to be scoped)
     ∥ T-027 (READY; cleanup lifecycle)
  → T-028 (BLOCKED; partial-purge retry design)
  → T-029 (shared input / job submission UI; after T-025/T-028)
   → T-030 (Resume Analyzer, evidence validation, real-model component and raw-input AI E2E baselines)
   → applicable threshold approvals (D-044/OQ-028) and T-030 verification
   → T-039A (first-slice Resume Analyzer result view and display verification)

Parallel evaluation track: T-017 (READY; local hardware benchmark, baselines, model-candidate
metadata and A–E ablation input; D-043/D-044).
```

Deferred safely (not on the slice): remaining tool workflows and their UI (T-031–T-038, T-039),
T-040–T-045 vault maintenance (already verified), T-044–T-052 release/hardening after their
dependencies (mandatory security/privacy/evaluation gates are NOT waived), vLLM (D-009), production
hosting/GPU rental/jurisdiction (D-027), and Phase 2/3 (T-053–T-057).

### Owner decisions recorded 2026-12-16

- **OQ-021 approved — D-042:** privacy-preserving HMAC-SHA-256 IP-based rate limiting with a
  ≥32-character secret, per-UTC-day derived keys, no raw-IP persistence/logging, short-lived Redis
  buckets, rotation-bypass prevention, trusted-proxy validation (no blind `X-Forwarded-For` trust),
  combined atomic IP + anonymous-session + global quotas, IPv4/IPv4-mapped/IPv6-/64/NAT handling,
  pseudonymous temporary identifiers, no permanent tracking.
- **Development/evaluation environment — D-043:** owner's existing Windows 11 PC (Ryzen 5 5600X 6C/12T,
  15.93 GB RAM, NVIDIA RTX 3060 12,288 MiB VRAM) and native Ollama 0.40.21 at
  `http://host.docker.internal:11434`; no Ollama in Docker; no automatic model download. Read-only
  inventory (2026-12-16) found installed models `qwen2.5:7b` (4.7 GB), `qwen3-coder-32k:latest`
  (18 GB), `qwen3-coder:30b` (18 GB). **Qwen3 8B is not installed**; it is an initial benchmark
  candidate only if available/compatible; `qwen2.5:7b` is an available local candidate; the initial
  candidate is not the final production model.
- **Evaluation direction — D-044:** use existing local hardware for initial evaluations; establish
  real-model baselines before requesting final numerical accuracy threshold approval (OQ-028 remains
  pending); strict security/privacy; synthetic/sanitized/versioned artifacts; start a manageable
  human-reviewed calibration dataset and propose an expansion plan based on observed errors and
  statistical uncertainty; select the independent judge model through calibration/benchmarking and
  prefer a different model family (OQ-023 remains open); do not weaken previously approved
  requirements.
- **Production/license — D-027/D-029/D-023:** production hosting, GPU rental, and jurisdiction
  deferred until local inference benchmarks are available; Apache-2.0 approved in principle subject
  to dependency and reused-code license compatibility checks; private GitHub repository confirmed
  with the owner configuring the remote (no automatic push or credentials).
- **Process correction — `AGENTS.md`/`prompts/*cycle.md`:** Manager exclusively owns `NOTES.md`,
  `REVIEW.md`, task statuses, and planning decisions; Coder writes implementation files/reports only;
  Reviewer writes only `reports/reviews/**`; Manager consolidates review findings into `REVIEW.md`;
  no agent marks its own implementation `VERIFIED`; review history preserved.

**Current action:** T-027 is `READY` for cleanup lifecycle verification (`prompts/task-027.md`).
T-025/T-025A are `VERIFIED` after RV-077, RV-078 and the Manager gate. T-028 is `BLOCKED` on
the partial-purge retry design. T-026 still needs a scoped graph limits and evaluation handoff.
T-017 remains `READY` in parallel.

**Manager sequencing decision (2026-12-16, D-041):** T-042 does not depend on T-028. The vault lifecycle UI
is client-only and has no job, progress, cancellation, or session-deletion surface; it lives in an
independent `(vault)` route group behind the existing root `AppShell`; and T-028 is itself gated behind
T-025 → T-024 → T-010/`OQ-021`. No acceptance criterion is weakened: T-028 keeps its full scope for the
tools, T-042's criteria and browser evidence are unchanged, and T-044 owns the later shell reconciliation.

### Local deployment status

- **2026-12-17 (T-025/T-025A verified):** Retained Mode A web `9563bccef103…` and AI/worker
  `dc87b020688c…`. Web/AI/Redis healthy, worker running, zero restarts, only loopback port
  3000 published. Public routes, internal AI health and Redis PING passed. The signed
  stub flow passed independently on isolated copies of the same images. No rebuild;
  mock inference is active and owner acceptance is pending. The job RPC is available; the browser
  job UI is not yet implemented.

- **2026-12-17 (T-024/T-024D verified):** Existing Mode A images retained; web `487c49038eb1…`,
  AI/worker `dc87b020688c…`. All services running, web/AI/Redis healthy, zero restarts, only
  loopback 3000 published. Public health/intake/vault and internal AI health passed, as did
  authenticated Redis PING. Signed submit/replay, mock result and web-triggered purge were
  independently verified on an isolated copy of the same images. Owner acceptance is pending.

- **2026-12-17 (T-024 candidate; Manager acceptance withheld):** The Coder-deployed Mode A
  web, AI and Redis are healthy; the private worker is running, all have zero restarts, and
  only loopback 3000 is published. `/health`, `/intake`, `/vault` and internal AI health
  returned 200; authenticated Redis PING passed. Mock inference; no active model or public job
  UI. No rebuild or redeploy by the Manager. Owner acceptance remains pending.

- **2026-12-16 (T-010A verified):** kept the already deployed Mode A web image `f4ef9e6a2cca…`
  running with `docker compose up -d --no-build --pull never --no-deps web`. Web/AI/Redis healthy,
  zero restarts and only loopback 3000 published; `/health`, `/vault`, `/intake` and internal AI
  health returned 200, Redis authenticated PING passed, and mock inference and proxy trust off
  were confirmed. No new build was required. Owner acceptance is not claimed.
- **2026-12-16 (T-010 candidate observed; acceptance blocked):** image `8570d928b4fe…` matches
  the Coder deployment report. Compose config check exit 0; all three services healthy, restarts
  0, only loopback 3000 published; `/health`, `/intake`, `/vault` all 200. Existing Mode A left
  running with trust off by default and mock inference; no new rebuild or deployment. Owner
  acceptance not claimed.

- **2026-12-16 (T-0431/T-043 verified, current state):** T-0431 is test-only; no rebuild/redeploy. The
  running Mode A stack (image `931159502e4c…`, the T-043 build verified on `bd3ea7b`) is healthy:
  `docker compose config --quiet` exit 0, `web`/`ai`/`redis` healthy, restart counts 0, only
  `127.0.0.1:3000` published, `/health` 200 `{"status":"ok","service":"web","version":"0.1.0"}`,
  `/vault` 200 (`Your vault`). Left running for owner testing; **owner acceptance is not claimed**.
- **2026-12-16 (T-043 deployed, pending gate at that time):** the T-043 coder rebuilt/redeployed `web` with the
  vault bundle/delete UI (image ID `931159502e4c…`, report 63.4 s build, zero Docker pull lines). I
  verified: `docker compose config --quiet` exit 0; `web`/`ai`/`redis` healthy, restart counts 0, only
  `127.0.0.1:3000` published; `/health` 200 `{"status":"ok","service":"web","version":"0.1.0"}`;
  `/vault` 200 with `Your vault`. A real-Chromium smoke against the deployed container passed (create →
  add encrypted record → metadata-only list (no plaintext marker in DOM) → export bundle
  `bundleVersion: 1`, SHA-256 checksum, 1 record, no phrase/plaintext → confirmation-gated record
  delete → confirmation-gated vault delete → create state → replace import restores 1 record;
  0 console errors). T-043 is NOT accepted yet (`BLOCKED` on `RV64-SF-001` → T-0431); the stack is
  left running for owner testing, **owner acceptance is not claimed**.
- **2026-12-16 (T-005B verified):** `web` rebuilt offline from cached layers
  (`docker compose build web` exit 0, 16 cached steps, zero pulls) and restarted with
  `docker compose up -d web`; `web`/`ai`/`redis` healthy, restart counts 0, only `127.0.0.1:3000`
  published. `/health` 200; `/vault` 200 serving the T-042/T-0421 vault UI (`Your vault`, opt-in copy,
  verbatim warning; security headers present; CSP is still T-045). KDF worker/WASM/error-code assets
  present in the image; Node smoke exit 0; `docker history` and web logs clean; web→AI internal health
  200. A real-Chromium smoke against the deployed container passed (create → reload locked → unlock,
  warning visible, no phrase in web storage, 0 console errors). Mode A is left running for owner
  testing; **owner acceptance is not claimed**.
- **2026-12-16 (T-042 cycle):** no redeploy happened. The running Mode A stack is still healthy
  (`web`, `ai`, `redis`; `/health` 200) but serves the pre-T-042 image: `/vault` returns 404.
  `docker compose config --quiet` exits 0; `docker compose build web` exits 1 with
  `Module not found: Can't resolve '@applysmart/encryption'` because the Dockerfile does not copy the
  workspace package (RV61-BLK-001). Fix task **T-005B** (`prompts/task-005B.md`) owns the build context
  and the redeploy; T-042 stays `BLOCKED` until then.
- **2026-12-16 (T-0421 verification):** still no redeploy at that point. T-0421 is `VERIFIED` (web-only
  changes) and commit `59de1e8` is titled "Implement T-005B…" but contains no `apps/web/Dockerfile`
  change and no `T-005B` report; `docker compose build web` still exits 1 with the same
  `@applysmart/encryption` module-not-found error. The healthy running stack still serves the pre-T-042
  image (`/health` 200, `/vault` 404). **At that point T-005B was still `READY` and unimplemented;
  superseded by the T-005B-verified entry above.**
- **Mode A (mock)** is running for owner testing: `web`, `ai`, `redis` healthy; web
  `http://127.0.0.1:3000` (`/health` 200, `/intake` 200); AI internal health 200; Redis authenticated
  `PONG`; only host port 3000 published; restart counts all 0.
- Application logs are single-line JSON with allowlisted keys only (T-012). No password, environment
  dump, request path, body, or traceback appears; uvicorn text/access lines are suppressed.
- Images rebuilt from local cache (`docker compose up -d --build`); no registry pull, no model download.
- **Mode B (native Ollama)** is verified but not started: it needs the owner's
  `APPLYSMART_AI_INFERENCE_MODEL` name and the documented `OLLAMA_HOST`/firewall steps
  (`ARCHITECTURE.md` §16.4).
- Owner acceptance of the running stack is **not claimed**; no manual testing has been reported yet.

#### Vertical-slice sequencing review (2026-12-14)

The first complete user-facing AI slice is resume upload → PDF text extraction (T-020, `VERIFIED`) →
structured resume analysis (T-030) → evidence validation (T-019, `VERIFIED`) → component evaluation
(T-013A, `VERIFIED`) → end-to-end evaluation (T-013C) → result display (T-039).

- Mandatory prerequisites that must not be skipped: T-005 (private topology), T-008/T-009 (session and
  internal authentication), T-011 (TTL/cleanup), T-024 (job lifecycle), T-026 (runtime bounds), T-018
  (injection-safe prompts), T-013C (raw-input E2E evaluation), T-012 (redaction/observability before
  any AI workflow handles data), and T-030/T-039.
- Safe to defer until the mock slice is demonstrable without weakening a privacy or security control:
  T-006 (CI), the vault tasks T-040–T-045, and the release-hardening tasks T-046–T-052. T-006 remains
  mandatory before release.
- Not deferrable as quality evidence: T-017, T-013E, and T-013F. They stay `BLOCKED` on hardware,
  judge, annotation, and threshold decisions, and no mock result may substitute for them.
- No dependency or board restructuring is made here. Changing the sequence or dropping a task requires
  owner approval.

### Decisions that must be approved before dependent tasks start

| Decision | Effect / blocks |
|---|---|
| D-042 (OQ-021) — privacy-preserving HMAC IP rate limiting | T-010/T-010A verified; T-050 must verify production ingress before enabling proxy trust |
| D-043 — owner local hardware + native Ollama | Resolved initial environment; T-017 `READY`; production hardware deferred (OQ-001/OQ-020) |
| D-044 — baselines before final thresholds; calibration/judge selection | Initial local evaluation policy accepted; OQ-024/OQ-025 resolved in direction; OQ-023 judge model open (T-013E `BLOCKED`); OQ-028 thresholds deferred (T-013F `BLOCKED`) |
| D-045 — first real-model vertical slice priority and T-039 split | T-027 selected while T-028 awaits partial-purge retry design; T-017 parallel; T-039A remains `TODO` |
| D-046 — single atomic job admission | T-024 owns the atomic charge/enqueue; T-025 connects the public job RPC |
| D-027 / D-029 — production hosting/jurisdiction; license | D-027 deferred until local benchmarks (T-050/release); D-029 Apache-2.0 accepted in principle subject to dependency/reused-code license compatibility checks |
| D-020 — Phase 2 OAuth | Deferred (T-053+) |
| D-023 — private GitHub remote | Policy confirmed; owner still must configure the remote (T-006A `BLOCKED`) |

### Blockers (current)

1. **No Git remote (owner action).** Private GitHub repository confirmed (D-023/OQ-013 resolved), but
   the owner has not configured the remote. T-006A remains `BLOCKED`; do not configure or push
   automatically.
2. **No final production model/artifacts (not blocking initial work).** Initial local evaluation
   environment is the owner's Windows PC + native Ollama (D-043); Qwen3 8B is not installed (no
   auto-download), `qwen2.5:7b` is available; initial candidates are not final selections
   (OQ-003/OQ-020 remain benchmark-driven). Production hosting/GPU rental/jurisdiction deferred
   until local benchmarks (D-027/OQ-001/OQ-012).
3. **Legal/privacy review of retention and hosting remains open.** D-017 development defaults are
   accepted; jurisdiction/legal basis deferred with D-027 (OQ-006/OQ-012). Owner approved the
   D-042 rate-limit design, not a legal compliance determination.
4. **External repositories are not audited.** `job-apply-t3` is unavailable (404); `pdf-service` and
   `gap-finder` have no detected license. No code may be copied (D-021). D-029 accepts Apache-2.0 in
   principle, but dependency/reused-code license compatibility checks remain before release.
5. **No approved judge model or final numeric thresholds.** OQ-023 remains open; judge selection is
   through calibration/benchmarking preferring a different model family (D-044). T-013E stays
   `BLOCKED` until a judge candidate is available/approved/installed. T-013F and final numeric
   thresholds (OQ-028) wait for real-model baselines; proposed thresholds remain unapproved.
6. **Evaluation hardware initial availability resolved; calibration capacity limited.** D-043/D-044
   allow T-017 initial local baselines; D-044 starts a manageable human-reviewed calibration dataset
   with an expansion plan based on observed errors/statistical uncertainty. No external/evaluator
   data leaves the host; no model auto-download.
7. **Toolchain verification debt (non-blocking).** The web test/lint/typecheck/build toolchain has not
   run on pinned Node 22, and PowerShell scripts have not run on PowerShell 7. Closing the debt needs
   owner authorization for a frozen-lockfile install in an isolated `node:22` container and for native
   `pwsh` or a PowerShell image. See `REVIEW.md` §8.6. This is not waived.

---

### Evaluation gate summary

Every AI-related task must name its component, workflow, and end-to-end coverage, baseline,
thresholds, token/latency budgets, and regression tolerance. The full definitions are in `EVALS.md`.
This matrix is the summary; a task is not `READY` if its row is missing or its suite does not exist.

| Task | Component evaluation | Workflow evaluation | End-to-end AI | Primary gate |
|---|---|---|---|---|
| T-014 | Provider contract/determinism | - | - | No quality claim |
| T-014A | Provider health/metadata/settings determinism | Mode B connectivity (live, optional) | - | No quality claim; T-017 owns benchmarks |
| T-015 | Metric correctness (meta) | Runner failure paths | — | Harness reproducible |
| T-016 | Structured-output dataset | Repair cap, timeout | — | First-pass ≥0.95; repair ≥0.99; invalid accepted 0 (proposed) |
| T-017 | Model/engine benchmark | — | A–E ablation on held-out | Evidence-based selection; no unmeasured claim |
| T-018 | Injection/adherence corpus | Prompt assembly isolation | — | Zero instruction escalation |
| T-019 | Claim verification (200 balanced) | — | — | Verifier FP ≤0.05, FN ≤0.01 (proposed) |
| T-020 | PDF extraction fixtures | — | — | Deterministic text/locators, no upload |
| T-023 | Redaction fixtures | — | — | Direct identifiers removed; no PII logs |
| T-024 | — | Job state/lifecycle | — | Completion ≥0.98; cleanup 100% |
| T-025 | — | Polling/cancel/error mapping | — | 100% terminal states |
| T-026 | — | Routing, limits, cancel, checkpoints | — | Limits 100%; no persistence |
| T-027 | — | Cleanup matrix | — | Zero surviving keys after retention |
| T-030 | Resume extraction (60+20) | Extraction failure/timeout | Resume analysis (30) | F1 ≥0.95; exact ≥0.98; unsupported 0 (proposed) |
| T-031 | JD extraction (60) | Extraction failure/normalization | JD analysis (30) | F1 ≥0.93; must/optional ≥0.95 (proposed) |
| T-032 | Retrieval (100 queries) | — | — | Recall@5 ≥0.90; Recall@10 ≥0.95 (proposed) |
| T-033 | Gap identification (50) | Conditional routing/retrieval/retry | Resume-to-JD gap (30) | F1 ≥0.90; citations ≥0.98; unsupported match 0 |
| T-034 | Questionnaire (50) | Unknown path, length, retrieval-first | Questionnaire (30) | Correct ≥0.90; unsupported 0; unknown 100% |
| T-035 | Resume generation (30) | Planner/generator/verifier, repair cap | Tailored resume (30) | Success ≥0.90; factual 100%; unsupported 0 |
| T-036 | Claim verification (200) | Repair loop, failure path | Resume/cover E2E | FP ≤0.05; FN ≤0.01; unsupported accepted 0 |
| T-037 | Cover letter (semantic + deterministic) | Retrieve/generate/verify | Cover letter (30) | Success ≥0.90; unsupported 0; length/tone ≥0.95 |
| T-038 | Deterministic PDF checks | — | Browser E2E only | Selectable text; not AI quality |
| T-039A | — | — | Browser E2E (first real-model slice result view) | Resume analysis results/evidence displayed; not AI quality by itself |
| T-039 | — | — | Browser E2E only | Journeys pass; not AI quality |
| T-046 | Adversarial/security corpus | Injection, cross-session, abuse | Model-dependent injection subset | Zero P0/P1; zero unauthorized action |
| T-047 | Privacy audit | Retention/cleanup | — | Every guarantee evidenced |
| T-048 | Per-tool benchmarks | — | All MVP tools | P50/P95/P99, tokens, cost, accuracy reported |
| T-053–T-057 | Phase 2/3 component suites | Routing/tool selection | Phase 2/3 E2E | Deferred; defined before implementation |

Non-AI tasks (T-001–T-013, T-021, T-022, T-040–T-045, T-010) use deterministic tests and
security/privacy evidence; they do not require model-quality gates, but they must not weaken one.
T-013A–T-013F implement the evaluation infrastructure itself and are verified by their own
meta-tests. T-017/T-030 real-model runs require the local D-043 environment, record baselines before
OQ-028 threshold approval (D-044), and never substitute mock results for required real-model
evidence. T-013E remains blocked until a judge candidate is available/approved; T-013F remains
blocked until baselines exist and OQ-028 is approved.

---

## 2. Task board

### Phase 0 — Foundations

#### T-001 — Repository scaffold and guardrails

- **Status:** `VERIFIED`
- **Verification:** RV-001 (independent review, PASS with suggestions) and Manager final gate on
  2026-12-13: structure verifier passed twice (exit 0), negative empty-root check failed correctly
  (exit 1), no `.env`/key/generated-artifact files, root configs inspected. PowerShell 7 execution
  remains NOT VERIFIED (`pwsh` unavailable); the SUG-001–SUG-005 suggestions are accepted as
  non-blocking follow-ups. See `REVIEW.md` §8.
- **Objective:** Create the monorepo directory skeleton, root configuration, placeholder documentation
  files, and a structure-verification script. No application code.
- **Requirements:** NFR-DEV-003, NFR-DEV-005, AGENTS.md
- **Dependencies:** None. Owner should resolve D-023 (Git) before review; it does not block file
  creation.
- **Scope:**
  - Create `apps/web`, `services/ai` (including `src/api`, `graphs`, `nodes`, `tools`, `retrieval`,
    `models`, `schemas`, `validators`, `security`, `workers`, `tests`, `evals` with `datasets`,
    `evaluators`, `runners`, `suites`, `fixtures`, `judges`, `registry`), `packages/contracts`,
    `packages/encryption`, `packages/ui`, `infrastructure/compose`, `prompts`, `reports/implementation`,
    `reports/reviews`, `reports/benchmarks`, `scripts`.
  - Add placeholder `README.md` files for top-level directories and `.gitkeep` for empty leaf dirs.
  - Add `.gitignore`, `.editorconfig`, `.gitattributes`, `.node-version`, root `package.json` (no
    dependencies), `pnpm-workspace.yaml`, `tsconfig.base.json`.
  - Add `scripts/verify-structure.ps1`.
- **Allowed paths:** `.gitignore`, `.editorconfig`, `.gitattributes`, `.node-version`, `package.json`,
  `pnpm-workspace.yaml`, `tsconfig.base.json`, `scripts/verify-structure.ps1`, `apps/web/README.md`,
  `services/ai/README.md`, `services/ai/src/**/.gitkeep`, `services/ai/tests/.gitkeep`,
  `services/ai/evals/**/.gitkeep`, `packages/*/README.md`, `infrastructure/README.md`,
  `infrastructure/compose/.gitkeep`, `reports/*/.gitkeep`.
- **Out of scope:** Application code, dependencies, Docker, Compose, CI, `.env`, AI calls, tests of
  app behavior, modifications to planning documents, Git operations.
- **Acceptance criteria:**
  1. The required directory tree exists and matches `ARCHITECTURE.md`.
  2. Root configuration files exist and contain no dependencies or secrets.
  3. `.gitignore` covers `.env`, `.env.*` (except `.env.example`), `node_modules/`, `.next/`,
     `__pycache__/`, `.venv/`, coverage, and local caches.
  4. `scripts/verify-structure.ps1` passes on a clean checkout and is idempotent.
  5. No `.env`, credential, key, binary, or real personal data is created.
  6. Planning documents are untouched.
- **Required tests:** Run the structure script twice; run a negative check against a temporary empty
  root and confirm exit code `1`; search for private-key markers and `.env` files without opening them.
- **Privacy/security:** No data processed. The `.gitignore` is a secret-leak control.
- **Performance:** N/A.
- **Deliverables:** Directory skeleton, root config, verification script,
  `reports/implementation/T-001.md`.

#### T-002 — Web application bootstrap (T3 subset)

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-002.md`
- **Implementation:** `reports/implementation/T-002.md` (PARTIAL)
- **Reviews:** `reports/reviews/RV-002.md` (FAIL; AC-12), `reports/reviews/RV-005.md` (FAIL; AC-6),
  `reports/reviews/RV-007.md` (final re-review PASS)
- **Verification:** RV-007 PASS and Manager final gate on 2026-12-13: lint, typecheck, 6 Vitest tests,
  build, `STRUCTURE OK` exit 0, and five consecutive `test:e2e` runs 5/5. Both prior blockers
  (RV2-BLK-001, RV5-SF-001) were fixed under T-002A/T-002B and independently verified. Node 22
  toolchain remains accepted review debt.
- **Objective:** Bootstrap `apps/web` with Next.js App Router, strict TypeScript, Tailwind, tRPC,
  Vitest, Playwright, a health endpoint, and a minimal accessible shell. No product features.
- **Requirements:** NFR-DEV-001, NFR-DEV-003, NFR-A11Y-001, D-001, D-014
- **Dependencies:** T-001
- **Scope:** Pin pnpm/Node versions; initialize Next.js; strict `tsconfig`; Tailwind + shadcn/ui base;
  tRPC router with `system.health`; `/health` route; root layout/error boundary; Vitest and Playwright
  config; multi-stage standalone Dockerfile; no auth/database/AI calls.
- **Allowed paths:** `apps/web/**`, `packages/ui/**`, `package.json`, `pnpm-workspace.yaml`,
  `pnpm-lock.yaml`, `tsconfig.base.json`, `.node-version`
- **Out of scope:** Sessions, tool pages, tRPC business procedures, AI service calls, vault, Compose,
  CI, external fonts/scripts, telemetry.
- **Acceptance criteria:** Install/build/typecheck/lint/unit/smoke pass; health endpoint returns a
  version but no internals; no secrets or telemetry; Docker image builds and runs as non-root; shell is
  keyboard-accessible.
- **Required tests:** Vitest health/unit; Playwright smoke for layout and health; `pnpm build`; strict
  typecheck; dependency install reproducible from lockfile.
- **Privacy/security:** No cookies or user data yet; no third-party scripts; security headers baseline.
- **Performance:** No latency claim; record bundle/build sizes for later comparison.
- **Deliverables:** Working web skeleton, Dockerfile, tests,
  `reports/implementation/T-002.md`.

#### T-002A — Structure verifier compatibility revision (fix RV2-BLK-001)

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-002-01.md`
- **Implementation:** `reports/implementation/T-002A.md`
- **Review:** `reports/reviews/RV-003.md` (PASS)
- **Verification:** RV-003 PASS and Manager final gate on 2026-12-13: verifier `STRUCTURE OK` exit 0
  (4 generated subtrees skipped), regression harness `ALL CASES PASSED` exit 0, `pnpm run
  verify:structure` exit 0. PowerShell 7 remains NOT VERIFIED (`pwsh` unavailable). RV3-SUG-001/002
  are non-blocking follow-ups.
- **Objective:** Make `scripts/verify-structure.ps1` usable after dependencies are installed and the
  web app is built, while preserving its structure and secret-detection checks.
- **Requirements:** NFR-DEV-004, NFR-SEC-014, D-015 (fast deterministic checks)
- **Dependencies:** T-001 (verifier), T-002 (review finding RV2-BLK-001)
- **Scope:** Skip generated/gitignored directories in the recursive scans; stop treating their
  presence as failure; add a self-contained PowerShell regression harness; keep all existing
  missing-path, empty-leaf, `.gitignore`, forbidden-secret-file, and private-key checks.
- **Allowed paths:** `scripts/verify-structure.ps1`, `scripts/test-verify-structure.ps1`,
  `reports/implementation/T-002A.md`
- **Out of scope:** Changes to `apps/web/**`, `.gitignore`, root manifests, lockfile, planning
  documents; resetting or deleting `node_modules`/`.next`; PowerShell 7-only syntax.
- **Acceptance criteria:**
  1. On the current installed repository (with `node_modules` and `.next`), the verifier exits 0 with
     `STRUCTURE OK`.
  2. `pnpm run verify:structure` exits 0.
  3. The regression harness passes all cases: installed tree, missing directory, missing root file,
     empty leaf, missing `.gitignore` pattern, project `.env`, `.env` only inside `node_modules`,
     private-key marker in a project text file, idempotence.
  4. Secret-like files in project source still fail; their contents are never printed.
  5. No generated directory is deleted to make the check pass.
  6. The report is complete and honest.
- **Required tests:** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-verify-structure.ps1`
  and the two verifier runs above.
- **Privacy/security:** Existence-only secret checks; canary values never printed; no network.
- **Performance:** N/A; record verifier runtime for information only.
- **Deliverables:** Revised verifier, regression harness, `reports/implementation/T-002A.md`.

#### T-002B — Playwright E2E determinism (fix RV5-SF-001)

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-002-02.md`
- **Implementation:** `reports/implementation/T-002B.md`
- **Review:** `reports/reviews/RV-006.md` (PASS)
- **Verification:** RV-006 PASS and Manager final gate on 2026-12-13: five consecutive
  `test:e2e` runs each 5/5 passed (exit 0), `pnpm run verify:structure` → `STRUCTURE OK` (exit 0).
  No assertion was weakened; `retries` remains 0. Node 22 toolchain remains NOT VERIFIED (review
  debt).
- **Objective:** Make the default Playwright command deterministic without weakening assertions or
  masking failures with retries.
- **Requirements:** NFR-DEV-004, NFR-A11Y-001 (test reliability), AGENTS.md §3.8
- **Dependencies:** T-002, T-002A (`VERIFIED`), RV-005
- **Scope:** Playwright config and/or E2E spec changes: workers/parallelism, expect timeout, server
  warm-up or built-server mode; per-run evidence.
- **Allowed paths:** `apps/web/playwright.config.ts`, `apps/web/e2e/**`,
  `reports/implementation/T-002B.md`
- **Out of scope:** Product source changes, new dependencies, weakening assertions, retries as the
  primary fix, other RV suggestions.
- **Acceptance criteria:** Five consecutive default `test:e2e` runs pass 5/5; no skipped/weakened
  tests; `retries` not used to hide flakes; Vitest/lint/typecheck/structure still pass.
- **Required tests:** Five consecutive `pnpm --filter @applysmart/web test:e2e`; Vitest; lint;
  typecheck; `pnpm run verify:structure`.
- **Privacy/security:** No product behavior change; keep same-origin and header assertions.
- **Performance:** Record run durations; no benchmark claim.
- **Deliverables:** Deterministic E2E configuration, `reports/implementation/T-002B.md`.

#### T-003 — AI service bootstrap (FastAPI)

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-003.md`
- **Implementation:** `reports/implementation/T-003.md`
- **Review:** `reports/reviews/RV-004.md` (PASS)
- **Verification:** RV-004 PASS and Manager final gate on 2026-12-13: `applysmart-ai:test` →
  21 passed (exit 0); runtime container → `/internal/v1/health` 200 with no-store, `/ready` 200,
  uid 10001, published only on `127.0.0.1:8001`; invalid config → exit 1 naming `app_env` with the
  sentinel absent; `pnpm run verify:structure` → `STRUCTURE OK` (exit 0). RV4-SUG-001
  (transitive `opentelemetry-api`) is a documented non-blocking follow-up; no OTel exporter exists.
- **Objective:** Bootstrap `services/ai` with FastAPI, typed config placeholders, health/readiness,
  Pytest, Ruff, and a non-root container. No jobs, queue, model, or LangGraph.
- **Requirements:** NFR-REL-005, NFR-DEV-002, NFR-DEV-003
- **Dependencies:** T-001
- **Scope:** FastAPI app; `/internal/v1/health` and `/ready` with dependency stubs; Pydantic settings
  skeleton; structured error shape; Pytest; Ruff/format/typecheck config; multi-stage Dockerfile; run
  tests in the container.
- **Allowed paths:** `services/ai/**`
- **Out of scope:** Redis, queue, worker, inference, LangGraph, job endpoints, contracts, real
  secrets.
- **Acceptance criteria:** Image builds; container is non-root; health returns 200; readiness fails
  clearly when a dependency is unavailable; tests run inside the container; no payload endpoints.
- **Required tests:** `docker build`; `docker run --rm ... pytest`; health/readiness via container;
  missing-config fail-fast (without printing values).
- **Privacy/security:** No user data; no debug routes; no secrets in image layers.
- **Performance:** No claim; record cold start.
- **Deliverables:** FastAPI skeleton, Dockerfile, tests,
  `reports/implementation/T-003.md`.

#### T-004 — Configuration, secrets, and environment contract

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-004.md`
- **Implementation:** `reports/implementation/T-004.md` (PARTIAL), `T-004A.md`, `T-004B.md`
- **Reviews:** `reports/reviews/RV-008.md` (FAIL), `RV-009.md` (FAIL), `RV-010.md` (T-004B PASS),
  `RV-037.md` (final re-review PASS)
- **Verification:** RV-037 PASS and Manager final gate on 2026-12-14: web 48 tests, lint/typecheck/build
  exit 0 with no secrets, AI suite 210 passed + 1 skipped, `STRUCTURE OK`. Node 22 and PowerShell 7
  remain **NOT RUN** and are tracked as environment debt in `REVIEW.md` §8.6, not as T-004 acceptance
  criteria.
- **Objective:** Define the environment contract with typed validation in web and AI, and a safe
  `.env.example` containing placeholder names only.
- **Requirements:** NFR-SEC-014, NFR-DEV-003
- **Dependencies:** T-002, T-003
- **Scope:** `.env.example`; Zod config for web; Pydantic settings for AI; required/optional/default
  handling; duration/int parsing; fail-fast; redacted startup logs; documentation of variable
  purpose (no values).
- **Allowed paths:** `.env.example`, `apps/web/src/server/config/**`, `apps/web/src/instrumentation.ts`
  (startup log wiring), `services/ai/src/config/**`, `services/ai/src/api/main.py` (startup log
  wiring), `infrastructure/README.md`, `apps/web/**` and `services/ai/**` test files
- **Out of scope:** Real secrets, Compose, secret managers, production deployment.
- **Acceptance criteria:** Missing required config fails with variable names only; invalid values
  fail; no secret value is printed; `.env.example` contains no real credentials; both services share
  consistent names for shared settings.
- **Required tests:** Missing/invalid/valid config; redaction sentinel; startup log inspection.
- **Privacy/security:** Placeholders only; never read or print `.env`.
- **Performance:** Config validation is startup-only; no runtime claim.
- **Deliverables:** Config modules, `.env.example`, tests,
  `reports/implementation/T-004.md`.

#### T-004A — Environment contract completion and AI config corrections

- **Status:** `VERIFIED` (completed via T-004B; T-004 final re-review RV-037 PASS)
- **Prompt:** `prompts/fix-T-004-01.md`
- **Implementation:** `reports/implementation/T-004A.md`
- **Reviews:** `reports/reviews/RV-009.md` (FAIL; RV8 findings resolved, web secret/URL validation gap),
  `RV-010.md` (T-004B PASS), `RV-037.md` (T-004 final re-review PASS)
- **Objective:** Complete the web configuration half (authorized `zod` dependency), fix AI URL
  redaction and unknown-variable handling, and prove cross-service duration semantics.
- **Requirements:** NFR-SEC-014, NFR-PRIV-008, NFR-DEV-003
- **Dependencies:** T-002, T-003, T-004 (partial), RV-008
- **Scope:** Add exact-pinned `zod` to `apps/web`; web config module + instrumentation + tests; AI
  `to_safe_dict` URL sanitization; reject unknown `APPLYSMART_AI_*`; docs alignment.
- **Allowed paths:** `apps/web/src/server/config/**`, `apps/web/src/instrumentation.ts`,
  `apps/web/package.json`, `pnpm-lock.yaml`, `apps/web/**` test files, `services/ai/src/config/**`,
  `services/ai/src/api/main.py`, `services/ai/tests/**`, `.env.example`, `infrastructure/README.md`,
  `reports/implementation/T-004A.md`
- **Out of scope:** Other app code, planning documents, rewriting the T-004 report.
- **Acceptance criteria:** Web config exists and is tested; no URL userinfo in logs; unknown AI
  variables rejected; shared duration vectors identical; build without secrets; all suites pass.
- **Required tests:** Web Vitest/lint/typecheck/build; AI container Pytest/Ruff/mypy; sentinel
  redaction; structure verifier.
- **Privacy/security:** Secrets and URL userinfo never logged; server-only boundary test.
- **Performance:** N/A.
- **Deliverables:** Web config module, AI fixes, tests, `reports/implementation/T-004A.md`.

#### T-004B — Web secret/URL validation and runtime fail-fast

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-004-02.md`
- **Implementation:** `reports/implementation/T-004B.md`
- **Review:** `reports/reviews/RV-010.md` (PASS)
- **Verification:** RV-010 PASS and Manager final gate on 2026-12-13: web test/lint/typecheck/build
  exit 0, AI container 57 tests passed, `pnpm run verify:structure` → `STRUCTURE OK` (exit 0).
  Node 22 toolchain remains NOT VERIFIED (review debt).
- **Objective:** Enforce the documented 32-character secret minimum and Redis URL scheme on the web
  side, and make instrumentation fail fast at runtime.
- **Requirements:** NFR-SEC-014, NFR-PRIV-008
- **Dependencies:** T-004A, RV-009
- **Scope:** Web schema refinements, Redis URL validation, instrumentation rethrow, tests.
- **Allowed paths:** `apps/web/src/server/config/env.ts`, `env.test.ts`, `parsers.ts` (if needed),
  `apps/web/src/instrumentation.ts`, `apps/web/src/instrumentation.test.ts` (if feasible),
  `reports/implementation/T-004B.md`
- **Out of scope:** AI code, `.env.example`, manifests, lockfile, planning documents, old reports.
- **Acceptance criteria:** Short secrets and malformed Redis URL rejected with variable-only messages;
  valid `redis://`/`rediss://` accepted; empty values absent in dev and required in production;
  instrumentation rethrows at runtime but stays build-safe; all suites pass; structure verifier OK.
- **Required tests:** Web Vitest/lint/typecheck/build; instrumentation fail-fast; AI container
  regression; structure verifier.
- **Privacy/security:** Redaction preserved; sentinel values never printed.
- **Performance:** N/A.
- **Deliverables:** Updated web config/instrumentation, tests, `reports/implementation/T-004B.md`.

#### T-005 - Docker Compose topology and network isolation

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-005.md`; correction `prompts/fix-T-005-01.md`
- **Implementation:** `reports/implementation/T-005.md`, `T-005A.md`
- **Reviews:** `reports/reviews/RV-038.md` (FAIL), `RV-039.md` (T-005A PASS), `RV-040.md` (final
  re-review PASS)
- **Verification:** RV-040 PASS and Manager final gate on 2026-12-14: plain/mock/ollama/vLLM configs
  exit 0 with `web`/`ai`/`redis` and one `127.0.0.1:3000` binding; plain `up -d --build` healthy; web
  and AI health 200; Redis uid 999 `redis`, `PONG` / `NOAUTH`, `save` empty, `appendonly no`,
  128 MB cap; only host port 3000; restart healthy; logs clean; teardown clean; web 48 tests +
  lint/typecheck/build; AI suite 210 passed + 1 skipped; Ruff/mypy exit 0; `STRUCTURE OK`.
  RV38-SUG-001 remains deferred.
- **Native Ollama amendment (2026-12-14):** Mode A topology is unchanged. Mode B is additive through a
  Compose override and starts no inference container, publishes no port, and keeps `backend`/`inference`
  internal. The base topology does not need re-review; T-014A carries the network and provider changes.
  `RV38-SUG-001` (pin the optional containerized Ollama image) only matters if Mode C is ever enabled.- **Dependencies:** T-002, T-003, T-004 (all `VERIFIED`)
- **Objective:** Bring up web, AI, and Redis locally with internal networks, healthchecks, Redis auth
  and no persistence, and a mock inference profile. No worker yet.
- **Requirements:** NFR-SEC-005, NFR-SEC-007, NFR-PRIV-012, NFR-DEV-001, NFR-DEV-002
- **Scope:** `docker-compose.yml`; `edge`, `backend`, `inference` networks; Redis `requirepass`, no
  RDB/AOF, no volume, memory limit; healthchecks; resource limits; `mock` profile; Ollama/vLLM
  service stubs behind profiles (no automatic model pull); PowerShell dev script.
- **Allowed paths:** `docker-compose.yml`, `infrastructure/**`, `scripts/dev.ps1`
- **Out of scope:** Worker service (T-024), TLS proxy (T-050), model downloads, application features.
- **Acceptance criteria:** `docker compose --profile mock up --build` starts web/AI/Redis healthy;
  AI and Redis have no host ports; web publishes only `127.0.0.1`; Redis persistence disabled; no
  committed secrets; restart works; logs contain no payloads.
- **Required tests:** `docker compose config`; startup smoke; port scan; Redis `CONFIG GET save` /
  `appendonly`; container restart; auth rejection without password.
- **Privacy/security:** Internal networks, no persistence, no public AI/Redis, no Docker socket.
- **Performance:** Record startup time; no target claim.
- **Deliverables:** Compose stack, dev script, run notes,
  `reports/implementation/T-005.md`.

#### T-005A — Compose default profile and Redis non-root correction

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-005-01.md`
- **Implementation:** `reports/implementation/T-005A.md`
- **Review:** `reports/reviews/RV-039.md` (PASS)
- **Verification:** RV-039 PASS and Manager final gate on 2026-12-14: plain/mock/ollama/vLLM configs
  exit 0 with `web`, `ai`, `redis` and only `127.0.0.1:3000` published; plain `up -d --build` started
  all three healthy; web/AI health 200; Redis `id -u` 999 / `id -un` `redis`; auth `PONG` and
  unauthenticated `NOAUTH`; `save` empty, `appendonly no`, `maxmemory` 134217728, `allkeys-lru`;
  `/data` and `/tmp` tmpfs; restart healthy; logs free of the password/env dump/traceback; teardown
  clean; web 48 tests + lint/typecheck/build exit 0; AI suite 210 passed + 1 skipped; Ruff/mypy exit 0;
  `STRUCTURE OK`. RV38-SUG-001 (pin the Ollama stub image) remains deferred pending registry access.
- **Dependencies:** T-002, T-003, T-004 (`VERIFIED`); T-005 implementation present
- **Objective:** Make the base web/AI/Redis stack start without a profile while retaining inference
  profiles, and run Redis as a non-root user with accurate hardening documentation.
- **Requirements:** NFR-SEC-005, NFR-SEC-007, NFR-PRIV-012, NFR-DEV-001, NFR-DEV-002
- **Scope:** Remove the `mock` profile from `web`; set `user: redis`; optionally make Redis read-only
  with a `/data` tmpfs; correct `infrastructure/README.md`; re-run all T-005 checks.
- **Allowed paths:** `docker-compose.yml`, `infrastructure/README.md`, `reports/implementation/T-005A.md`;
  `scripts/dev.ps1` only if the profile change makes an existing command incorrect.
- **Out of scope:** Application code, tests, dependencies, manifests, lockfiles, contracts, planning
  documents, old reports, worker/proxy tasks.
- **Acceptance criteria:** Plain `docker compose config` includes web/ai/redis and only
  `127.0.0.1:3000`; plain `up` is healthy; mock/ollama/vllm configs still validate; Redis `id -u` is
  non-zero; auth/no-persistence/memory-cap/no-volume unchanged; logs clean; regressions and structure
  verifier pass; report complete.
- **Required tests:** All-profile config; plain startup/health; Redis identity, auth, persistence,
  memory, filesystem; port scan; restart/logs/cleanup; dev script; web/AI suites; Ruff/mypy;
  structure verifier; negative interpolation and port conflict.
- **Privacy/security:** Loopback-only web port, internal networks, non-root Redis, ephemeral Redis,
  no Docker socket, no real secret, no payload logs.
- **Performance:** Record startup time; no product claim.
- **Deliverables:** Corrected Compose/README, `reports/implementation/T-005A.md`.

#### T-005B — Web production image build context includes workspace packages

- **Status:** `VERIFIED` (RV-063 PASS + Manager gate on the working tree, 2026-12-16)
- **Prompt:** `prompts/task-005B.md`
- **Source finding:** `RV61-BLK-001` (BLOCKER — the web image cannot be built, so T-042 cannot be
  deployed; out of T-042's allowed files) — **closed**
- **Dependencies:** T-005A (`VERIFIED`), T-042/T-0421 at `59de1e8` (the first web consumer of a
  workspace package; T-0421 corrections are `VERIFIED`)
- **Implementation:** `reports/implementation/T-005B.md` (working tree, uncommitted at verification;
  edits `apps/web/Dockerfile` and `apps/web/Dockerfile.dockerignore`)
- **Review:** `reports/reviews/RV-063.md` (PASS; 1 suggestion `RV63-SUG-001` accepted as in-scope)
- **Manager gate note (2026-12-16):** reproduced on the working tree: `docker compose config --quiet`
  exit 0; `docker compose build web` exit 0 from cached layers (16 cached steps, zero pulls);
  `docker compose up -d web` left `web`/`ai`/`redis` healthy with restart counts 0, only
  `127.0.0.1:3000` published, `web` user `node`; `/health` 200
  `{"status":"ok","service":"web","version":"0.1.0"}`; `/vault` 200 with `Your vault`, the opt-in copy,
  and the verbatim warning; security headers present (CSP remains T-045); KDF worker/WASM/error-code
  assets present; Node smoke exit 0; `docker history` and web-log pattern scans 0 matches; web→AI
  internal health 200; contracts up to date, `STRUCTURE OK`, tree and explicit untracked scans `OK`,
  CI fixtures 54/54, offline subset exit 0; real-Chromium smoke against the deployed container passed
  (create → reload locked → unlock, warning visible, no phrase in web storage, 0 console errors).
  `RV63-SUG-001`: editing `apps/web/Dockerfile.dockerignore` is the effective Dockerfile-specific ignore
  change and the minimal exclusion removal needed for the authorized COPY lines; accepted as within
  scope, no follow-up. **Verification is against the working tree — if the owner's commit differs from
  it, verification is void.**
- **Note (2026-12-16, Manager):** commit `59de1e8` is titled "Implement T-005B: Fix Docker build context…"
  but its diff contains only the T-0421 correction, RV-062, and planning/prompt documents; the actual
  T-005B changes are the uncommitted working-tree edits to `apps/web/Dockerfile`,
  `apps/web/Dockerfile.dockerignore`, and `reports/implementation/T-005B.md` verified by RV-063 and the
  Manager gate on 2026-12-16.
- **Objective:** Make `apps/web/Dockerfile` build a production image that includes the workspace package
  `@applysmart/encryption`, so `docker compose up -d --build web` serves `/vault`.
- **Requirements:** NFR-DEV-001/002, NFR-SEC-005, NFR-SEC-007; `ARCHITECTURE.md` §15.2
- **Scope:** `apps/web/Dockerfile` (copy workspace manifests and sources; keep the digest-pinned base
  image, non-root runner, standalone output, healthcheck); optional `.dockerignore` limited to build
  performance; `reports/implementation/T-005B.md`.
- **Allowed paths:** `apps/web/Dockerfile`, `.dockerignore` (create only if needed),
  `reports/implementation/T-005B.md`
- **Out of scope:** `docker-compose.yml` and all other Compose/override files, base-image or dependency
  changes, `--no-frozen-lockfile`, publishing any additional port, `USER root`, healthcheck weakening,
  application code, lockfile changes, planning documents.
- **Acceptance criteria:** `docker compose config --quiet` exit 0; `docker compose build web` exit 0 with
  no registry pull beyond already-cached layers; `docker compose up -d web` leaves `web` healthy with
  restart count 0 and only `127.0.0.1:3000` published; `/health` 200 and `/vault` 200; the standalone
  bundle resolves the encryption dependency chain (`hash-wasm` present in the runtime image); the
  `web`/`ai`/`redis` stack stays healthy and unrelated services are not rebuilt unnecessarily.
- **Required tests:** compose config; image build; container health; `/health` and `/vault` status;
  runtime dependency presence check; `scripts/ci/secret-scan.ps1` (tree + untracked);
  `scripts/ci/tests.ps1` 54/54; offline subset; `STRUCTURE OK`.
- **Privacy/security:** No secrets in build args/layers; keep non-root, digest-pinned base, single
  published loopback port, unchanged healthcheck; no debug tooling left in the image.
- **Performance:** Record build time and image size delta; no benchmark requirement.
- **Deliverables:** Corrected Dockerfile (and optional `.dockerignore`), `reports/implementation/T-005B.md`.

#### T-006 — CI baseline and dependency/security scanning

- **Status:** `VERIFIED` (via T-0061 → T-0061A; final re-review RV-055 PASS)
- **Prompt:** `prompts/task-006.md`; corrections `prompts/fix-T-006-01.md`, `prompts/fix-T-0061-01.md`
- **Dependencies:** T-002, T-003, T-004 (all `VERIFIED`)
- **Implementation:** `reports/implementation/T-006.md`, `T-0061.md`, `T-0061A.md`
- **Reviews:** `reports/reviews/RV-053.md` (FAIL: `RV53-SF-001`, `RV53-SUG-001`), `RV-054.md` (FAIL:
  `RV54-SF-001`), `RV-055.md` (T-0061A PASS; covers T-0061 and T-006)
- **Verification:** RV-055 PASS and Manager final gate on 2026-12-15 (committed tree at HEAD `e34052c`):
  offline CI tests `54 passed, 0 failed`; standalone `secret-scan.ps1`, `workflow-lint.ps1`, and
  `lockfile-check.ps1` `OK` with exit 0 from the repository root and from a temp directory; seeded
  synthetic AWS key in an absolute path and a relative explicit path → exit 1 with
  `path:line:patternName` only and no value echoed; current workflow passes the lint while a copy with
  `id-token: write` fails `E_WORKFLOW_PERMISSIONS` and inline `{contents: read}` passes; full
  `scripts/ci.ps1 -Offline -Json` exit 0 with `structure/contracts/web/ai/evals/secrets/lockfile=pass`,
  `audit/image=not_run (offline)`, `ok=true`; `-Only nope` exits 2; subset run exits 0; contract check
  `Contracts are up to date.`; `STRUCTURE OK`. Hosted run, live scanners, and real YAML parse remain
  `NOT RUN` (T-006A).
- **Objective:** Add CI that runs structure, lint, typecheck, unit/contract tests, and dependency/
  secret/image scans without a GPU or network model.
- **Requirements:** NFR-DEV-004, NFR-SEC-012, NFR-EVAL-005, D-023
- **Scope:** Provider-neutral `scripts/ci.ps1`; a GitHub Actions workflow under the D-023 private-GitHub
  decision; `pnpm audit`, pip-audit, secret scan, lockfile check, contract drift check; a fast-evaluation
  hook that runs the deterministic suites when they exist (T-013F owns the gate); fail on high/critical
  findings. **Manager split (2026-12-15):** hosted-runner activation on a clean checkout moves to
  `T-006A` (blocked on the owner configuring the D-023 remote); T-006 delivers and verifies the
  pipeline, scans, gate logic, and workflow definition locally/offline.
- **Allowed paths:** `.github/workflows/**`, `scripts/ci.ps1`, `scripts/ci/**`, `package.json`,
  `services/ai/**/pyproject.toml` (CI config only), `reports/implementation/T-006.md`
- **Out of scope:** Deployment, GPU benchmarks, live model tests, release signing, evaluation metric
  implementation, installing new dependencies, hosted-runner execution (T-006A).
- **Acceptance criteria:** The local pipeline runs the documented gates green and emits machine-readable
  status; no secrets required; no live model; contract drift fails; a seeded high/critical dependency
  finding fails (fixture-tested); the secret scan detects a seeded fake secret and ignores allowlisted
  placeholders; the fast-evaluation hook runs the deterministic suites and skips cleanly when absent;
  the workflow is least-privilege, action-pinned, and passes the structural lint; artifacts/logs contain
  no payloads. Hosted execution is explicitly `NOT RUN` and owned by T-006A.
- **Required tests:** Run `scripts/ci.ps1 -Offline` on the working tree; per-step negative tests with
  fixtures (drift, high/critical audit finding, seeded secret, unpinned action, over-broad permission);
  workflow structural lint; scan-status reporting; no-network assertion for the deterministic steps.
- **Privacy/security:** No real data in CI; pinned actions; least-privilege token; no secret values in
  output; scan fixtures use obvious fake values only.
- **Performance:** CI time target is informational; no product claim.
- **Deliverables:** CI config, local script, scan baseline, `reports/implementation/T-006.md`.

#### T-006A — Hosted CI activation

- **Status:** `BLOCKED` (owner configures the private-GitHub remote; OQ-013 policy resolved 2026-12-16
  as private GitHub/D-023; remote configuration and hosted first run remain owner action)
- **Prompt:** none yet (generated when unblocked)
- **Dependencies:** T-006, D-023 owner action
- **Objective:** Run the T-006 workflow on a clean checkout on the hosted runner and record the run.
- **Scope:** First hosted run, branch protection/required checks, artifact retention, and a recorded
  green/red baseline; no new pipeline logic.
- **Out of scope:** Changing the T-006 gates or thresholds; deployment.
- **Acceptance criteria:** A hosted run on a clean checkout executes the T-006 pipeline, required checks
  are enforced, and the run log contains no secrets or payloads.
- **Privacy/security:** Owner-owned remote; least-privilege token; no secrets in logs.
- **Deliverables:** Hosted run evidence, `reports/implementation/T-006A.md`.

#### T-0061 — CI lint permissions enforcement and standalone helper usability

- **Status:** `VERIFIED` (via T-0061A; RV-055 PASS)
- **Prompt:** `prompts/fix-T-006-01.md`; correction `prompts/fix-T-0061-01.md`
- **Parent:** T-006 (`VERIFIED` via T-0061/T-0061A)
- **Dependencies:** T-006 implementation present; T-002, T-003, T-004 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-0061.md`, `T-0061A.md`
- **Reviews:** `reports/reviews/RV-054.md` (FAIL: `RV54-SF-001` standalone `secret-scan.ps1` still derives
  root `scripts`; `RV53-SF-001` confirmed resolved, `RV53-SUG-001` resolved for
  workflow-lint/lockfile-check), `RV-055.md` (T-0061A PASS; covers T-0061)
- **Verification:** RV-055 PASS and Manager final gate on 2026-12-15 (same gate as T-006): tests 54/54;
  all three helpers standalone `OK` from repo root and temp dir; permission mutations fail with
  `E_WORKFLOW_PERMISSIONS`; offline pipeline exit 0; contract check and `STRUCTURE OK` clean;
  `RV53-SF-001`, `RV53-SUG-001`, and `RV54-SF-001` all closed.
- **Objective:** Make the workflow lint reject any permission beyond exactly `contents: read` at every
  level and in inline form, and make the standalone CI helpers resolve the repository root and explicit
  paths correctly.
- **Requirements:** NFR-SEC-012, NFR-DEV-004, NFR-EVAL-005, D-023
- **Scope:** Parse every `permissions:` block (top-level, job-level, inline) and accept only
  `contents: read`; reject write scopes, `read-all`/`write-all`, empty blocks, and extra scopes with the
  stable code `E_WORKFLOW_PERMISSIONS`; fix root derivation and absolute-path handling in
  `workflow-lint.ps1`, `lockfile-check.ps1`, and `secret-scan.ps1`; extend the offline fixture suite.
- **Allowed paths:** `scripts/ci/**`, `.github/workflows/**` (only if the tightened lint exposes a real
  violation), `reports/implementation/T-0061.md`
- **Out of scope:** `ci.ps1` step semantics, dependency/lockfile changes, application code, datasets,
  hosted execution, real YAML parsing.
- **Acceptance criteria:** Every listed permission mutation fails; the current workflow passes; new
  fixtures cover each mutation; all helpers run standalone from any directory and exit 0 on the clean
  tree; secret scan accepts absolute explicit paths without printing values; the offline pipeline stays
  green with unchanged statuses/exit codes; tests grow from 34; contract check and `STRUCTURE OK`
  unchanged; no Git write.
- **Required tests:** `scripts/ci/tests.ps1`; `ci.ps1 -Offline -Json`; standalone workflow-lint and
  lockfile-check; contract check; structure verifier; seeded-secret and malformed-audit regressions;
  permission mutations (id-token/issues/deployments write, read-all, write-all, empty, extra read scope,
  job-level write, inline forms).
- **Privacy/security:** Findings remain `path:line:patternName`; no secret values; synthetic fixtures
  only; no network or dependency.
- **Performance:** Informational runtime only; no caching.
- **Deliverables:** Corrected lint/helpers and tests, `reports/implementation/T-0061.md`.

#### T-0061A — Standalone secret-scan root correction

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-0061-01.md`
- **Parent:** T-0061 (`VERIFIED` via this task); T-006 also `VERIFIED`
- **Dependencies:** T-0061 implementation present (HEAD `7414b68`); T-006 implementation present; T-002, T-003, T-004 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-0061A.md` (commit `e34052c`)
- **Review:** `reports/reviews/RV-055.md` (PASS; 0 blockers, 0 should-fix, 0 suggestions)
- **Verification:** RV-055 PASS and Manager final gate on 2026-12-15: offline tests 54/54; standalone
  `secret-scan.ps1` `OK`/exit 0 from repo root and from `$env:TEMP`; allowlist diff is root derivation and
  `OK` output only; seeded synthetic key absolute and relative → exit 1, value-free finding; offline
  pipeline exit 0 with seven deterministic steps pass and audit/image `not_run (offline)`; contract check
  and `STRUCTURE OK` clean.
- **Objective:** Derive the repository root as the grandparent of the script directory so the standalone
  secret scan uses repository-relative tracked paths, applies the exact-path allowlist correctly, and
  exits 0 with `OK` on the clean tree from any working directory.
- **Requirements:** NFR-SEC-012, NFR-DEV-004, NFR-EVAL-005
- **Scope:** `scripts/ci/secret-scan.ps1` root derivation and standalone entry; regression cases in
  `scripts/ci/tests.ps1`.
- **Allowed paths:** `scripts/ci/secret-scan.ps1`, `scripts/ci/tests.ps1`, `reports/implementation/T-0061A.md`
- **Out of scope:** Allowlist widening, pattern changes, `ci.ps1` semantics, workflow changes, dependency
  or lockfile changes, hosted execution, real YAML parsing.
- **Acceptance criteria:** Standalone scan exits 0 with `OK` from a temp directory and from the repo root;
  repo-relative allowlist still suppresses only documented placeholders; absolute and relative explicit
  paths behave as documented; no value ever printed; tests grow from 49 and pass; offline pipeline
  unchanged; contract check and `STRUCTURE OK` unchanged; no Git write.
- **Required tests:** `scripts/ci/tests.ps1`; `ci.ps1 -Offline -Json`; standalone secret-scan from temp and
  repo root; seeded absolute fake key (finding, value absent); relative explicit path; contract check;
  structure verifier.
- **Privacy/security:** Value-free findings only; synthetic fixtures only; no network or dependency.
- **Performance:** Suite runtime in seconds; informational only.
- **Deliverables:** Corrected scan root, regression tests, `reports/implementation/T-0061A.md`.

#### T-007 — Contract pipeline (Pydantic → JSON Schema → Zod/TypeScript)

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-007.md`
- **Implementation:** `reports/implementation/T-007.md`
- **Reviews:** `reports/reviews/RV-012.md` (FAIL), `RV-013` (FAIL), `RV-014` (T-007B PASS), `RV-015.md`
  (final re-review PASS)
- **Verification:** RV-015 PASS and Manager final gate on 2026-12-14: AI container 69 passed, contracts
  test/typecheck/build exit 0, drift `-Check` exit 0, web 48 passed, `STRUCTURE OK`. All prior findings
  resolved. Node 22 toolchain remains NOT VERIFIED.
- **Objective:** Establish the single-source-of-truth schema pipeline and the base job/error envelope.
- **Requirements:** FR-JOB-009, NFR-DEV-003, D-006
- **Dependencies:** T-002, T-003
- **Scope:** Pydantic base models (`extra="forbid"`); generation script; JSON Schema; generated Zod/
  TypeScript; contract fixtures; versioning policy; CI drift check; both-sides validation helpers.
- **Allowed paths:** `services/ai/src/schemas/**`, `packages/contracts/**`,
  `scripts/generate-contracts.*`, `package.json`, `pnpm-lock.yaml`, `services/ai/tests/**`
- **Manager authorization (2026-12-13):** exact-pinned `zod` in `packages/contracts` and one pinned
  JSON-Schema-to-Zod converter as a root devDependency; no other dependency.
- **Out of scope:** Tool-specific resume/JD/evidence schemas (T-019/T-021/T-022), job endpoints.
- **Acceptance criteria:** Generation is deterministic; generated files contain a header; unknown
  fields are rejected; fixtures parse on both sides; drift check fails after manual edit.
- **Required tests:** Generate twice and compare; Pydantic/Zod fixture round-trip; unknown-field
  rejection; version presence; CI drift.
- **Privacy/security:** Fixtures synthetic; no secrets.
- **Performance:** N/A.
- **Deliverables:** Generator, generated package, fixtures, tests,
  `reports/implementation/T-007.md`.

#### T-007A - Contract versioning, inliner approval, and docs alignment

- **Status:** `VERIFIED` (completed via T-007B; T-007 final re-review RV-015 PASS)
- **Prompt:** `prompts/fix-T-007-01.md`
- **Implementation:** `reports/implementation/T-007A.md`
- **Reviews:** `reports/reviews/RV-013.md` (FAIL; missing TS version test), `RV-014` (T-007B PASS),
  `RV-015.md` (T-007 final re-review PASS)
- **Objective:** Add `schemaVersion` to the error envelope with a version-presence test, formally approve and test the `$ref` inliner, and align contract documentation.
- **Requirements:** FR-JOB-009, D-006
- **Dependencies:** T-007, RV-012
- **Scope:** `ErrorResponse.schemaVersion`; regenerated contracts; version test; inliner unit tests and approval note; snake_case/alias docs or field alignment; contracts README rebuild note.
- **Allowed paths:** `services/ai/src/schemas/**`, `services/ai/tests/**`, `packages/contracts/**`, `scripts/generate-contracts.mjs`, `scripts/generate-contracts.ps1`, `scripts/generate-contracts.test.mjs`, `reports/implementation/T-007A.md`
- **Out of scope:** New converter, new dependency, tool-specific schemas, planning documents, editing T-007.md.
- **Acceptance criteria:** `ErrorResponse` includes `schemaVersion` (default `1.0.0`); version-presence test covers every top-level object contract; inliner has nested/recursive/conflict tests; docs align; all suites, drift check, and structure verifier pass.
- **Required tests:** AI container Pytest/Ruff/mypy; contracts Vitest/typecheck/build; inliner `node --test`; drift check clean/edit/regenerate; web regression; structure verifier.
- **Privacy/security:** Synthetic fixtures only; no secrets.
- **Performance:** N/A.
- **Deliverables:** Corrected contracts, tests, `reports/implementation/T-007A.md`.

#### T-007B — Zod version-presence test and documentation correction

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-007-02.md`
- **Implementation:** `reports/implementation/T-007B.md`
- **Review:** `reports/reviews/RV-014.md` (PASS)
- **Verification:** RV-014 PASS and Manager final gate on 2026-12-14: contracts test/typecheck/build
  exit 0, drift `-Check` exit 0, AI container 69 passed, web 48 passed, `STRUCTURE OK`.
- **Objective:** Add the missing TypeScript assertions that every top-level envelope's generated Zod object exposes `schemaVersion`, and correct the overstated documentation.
- **Requirements:** FR-JOB-009, D-006
- **Dependencies:** T-007A, RV-013
- **Scope:** Contracts test additions, README wording, negative-proof run, report.
- **Allowed paths:** `packages/contracts/tests/contracts.test.ts`, `packages/contracts/README.md`, `reports/implementation/T-007B.md`
- **Out of scope:** Pydantic models, generated artifacts (unless regeneration is required), AI code, other docs, planning documents.
- **Acceptance criteria:** TS tests assert `schemaVersion` on `ErrorResponseSchema`, `JobCreatedSchema`, `JobStatusSchema`; removing the property from a temporary local copy makes them fail; README no longer overstates; all suites pass.
- **Required tests:** Contracts Vitest/typecheck/build; drift check; AI container regression; web regression; structure verifier.
- **Privacy/security:** Synthetic fixtures only; no secrets.
- **Performance:** N/A.
- **Deliverables:** Updated contracts tests/README, `reports/implementation/T-007B.md`.

#### T-008 - Anonymous session service and ownership guard

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-008.md`
- **Dependencies:** T-004, T-005, T-007 (all `VERIFIED`)
- **Authorized dependency:** `redis@6.4.0` (exact) in `apps/web`; no other manifest change.
- **Implementation:** `reports/implementation/T-008.md`
- **Review:** `reports/reviews/RV-041.md` (PASS; 3 suggestions)
- **Verification:** RV-041 PASS and Manager final gate on 2026-12-14: web 12 files / 84 tests passed,
  lint/typecheck/build exit 0 with 0 `APPLYSMART*` variables and no Redis listener; AI suite 210 passed
  + 1 skipped; Ruff/mypy exit 0; `STRUCTURE OK`. Cookie attributes, constant-time HMAC verification,
  idle/absolute TTL caps, origin guard, non-enumerating ownership, and the exact-pinned dependency were
  independently confirmed. `RV41-SUG-001` (purge when the record is absent) is carried into T-024,
  `RV41-SUG-002` (typed storage-outage code) into T-025, and `RV41-SUG-003` (origin-enforcing mutation
  middleware) into T-025.
- **Objective:** Implement anonymous sessions, signed cookies, server-side TTL records, session
  deletion, and the ownership guard used by all job procedures.
- **Requirements:** FR-SES-001–006, NFR-SEC-002, NFR-SEC-003, D-002, D-017
- **Dependencies:** T-004, T-005, T-007
- **Scope:** Redis session record; 256-bit ID; HMAC cookie; `session.ensure`/`session.delete`; CSRF/
  origin checks for mutations; ownership helper; TTLs; purge call stub to AI; tests.
- **Allowed paths:** `apps/web/src/server/session/**`, `apps/web/src/server/trpc/**`,
  `apps/web/src/app/api/trpc/**`, `apps/web/**` tests
- **Out of scope:** Rate limiting, job endpoints, UI beyond a minimal delete control, AI job purge
  implementation.
- **Acceptance criteria:** Cookie attributes correct; forged/unsigned/expired cookies rejected; no
  client-supplied ID accepted; session delete invalidates and purges; foreign IDs return not-found;
  no PII stored; TTLs enforced.
- **Required tests:** Cookie attributes; forgery/fixation; expiry; deletion; cross-session helper;
  CSRF/origin; Redis TTL inspection.
- **Privacy/security:** No IP/User-Agent storage; no cookie logging; Redis ephemeral.
- **Performance:** Session lookup is one Redis call; record measured p50 for later.
- **Deliverables:** Session service, tRPC procedures, tests,
  `reports/implementation/T-008.md`.

#### T-009 - Internal service authentication and request context

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-009.md`
- **Dependencies:** T-004, T-005, T-007 (all `VERIFIED`)
- **Authorized dependency:** `redis==6.4.0` (exact) in `services/ai`; test image rebuilt.
- **Implementation:** `reports/implementation/T-009.md`
- **Review:** `reports/reviews/RV-042.md` (PASS; 2 suggestions)
- **Verification:** RV-042 PASS and Manager final gate on 2026-12-14: AI image rebuilt with
  `redis==6.4.0` verified inside; AI suite 232 passed + 1 skipped (image and mounted-source runs);
  Ruff/mypy exit 0 (42 files); web 15 files / 97 tests, lint/typecheck/build exit 0 with 0
  `APPLYSMART*` variables; `STRUCTURE OK`. The cross-language vector was recomputed independently:
  body SHA-256 `2d384245…128a`, signature `7fad30b8…21e0`, matching both suites. `RV42-SUG-001`
  (uppercase the method in the signer) and `RV42-SUG-002` (protect the exact `/internal/v1` path) are
  carried as required scope in T-024, where the first real internal caller and routes are added.
- **Objective:** Authenticate web→AI requests with HMAC, timestamp, nonce, and body hash; propagate
  request IDs; reject replay.
- **Requirements:** NFR-SEC-005, NFR-SEC-006, D-012
- **Scope:** Web signer; FastAPI middleware; nonce Redis; timestamp skew; constant-time compare;
  request ID; health/ready endpoints; tests.
- **Allowed paths:** `apps/web/src/server/ai/**`, `services/ai/src/api/**`,
  `services/ai/src/security/**`, `packages/contracts/**`, tests
- **Out of scope:** Job routes, mTLS, key rotation automation.
- **Acceptance criteria:** Valid request accepted; missing/invalid signature rejected; stale
  timestamp rejected; replayed nonce rejected; body/path/method tampering rejected; secrets never
  logged.
- **Required tests:** Signature vectors; skew; replay; tamper; constant-time code review; log
  sentinel.
- **Privacy/security:** Service secret via config; private network; no payload logs.
- **Performance:** HMAC adds negligible overhead; measure if needed.
- **Deliverables:** Signer/middleware, tests,
  `reports/implementation/T-009.md`.

#### T-010 - Rate limiting, quotas, and abuse controls

- **Status:** `VERIFIED` (2026-12-16; RV-066/RV-067 and Manager gate at `28d501e`)
- **Prompt:** `prompts/task-010.md`
- **Evidence:** `reports/implementation/T-010.md`, `reports/reviews/RV-066.md`, corrective T-010A
  and `reports/reviews/RV-067.md`; earlier withheld acceptance is preserved in `REVIEW.md`.
- **Decision:** D-042 — privacy-preserving HMAC-SHA-256 IP rate limiting (owner 2026-12-16)
- **Objective:** Protect the service from per-session, per-IP-bucket, and global abuse with
  atomic Redis counters and typed retry responses, without persisting or logging raw IPs.
- **Requirements:** FR-JOB-008, NFR-SEC-004, NFR-PRIV-005/008, OQ-021/D-042
- **Dependencies:** T-008, T-009 (`VERIFIED`)
- **Scope:** Per-session active/daily quotas; per-IP short-window request limit and per-IP daily
  quota with HMAC-SHA-256 daily-derived buckets (per-UTC-day subkeys; no raw IP persistence/logging);
  global submission-cap hook; trusted-proxy boundary config (headers ignored by default; validated
  right-most hop only when enabled; other headers ignored; malformed/missing → shared unknown
  bucket); IPv4 / IPv4-mapped / IPv6-/64 canonicalization; combined atomic all-or-none consume;
  429/`Retry-After`/`retryAfterSeconds`; fail-closed store outage; config; metrics; tests.
- **Allowed paths:** `apps/web/src/server/rate-limit/**`, `apps/web/src/server/config/**`,
  `apps/web/src/server/trpc/**`, `apps/web/src/server/observability/**` (metrics/error mapping only),
  `apps/web/src/app/api/trpc/**` (HTTP adapter/headers only if needed), `apps/web/**` tests,
  `services/ai/src/config/**` (only if shared contract needed), `.env.example`,
  `reports/implementation/T-010.md`
- **Out of scope:** Queue-depth cap and worker concurrency (T-024), job procedures/UI (T-024/T-025),
  CAPTCHA/proof-of-work, raw-IP storage/logging, new dependencies, Compose/Dockerfile changes,
  planning documents.
- **Acceptance criteria:** D-042 constraints enforced: HMAC-SHA-256 daily-derived IP buckets; no raw
  IP in keys/values/logs/errors/metrics; daily rotation cannot reset an in-flight window; IPv4,
  IPv4-mapped, IPv6/64, and shared NAT handled; spoofed forwarding headers ignored/untrusted by
  default and strictly validated when trusted-proxy mode is explicitly enabled; combined IP +
  anonymous-session + global limits consumed atomically; 429/tRPC `TOO_MANY_REQUESTS` with safe
  `retryAfterSeconds`/`Retry-After`; storage failure fails closed; counters expire at window end
  (short ≤1 h, daily ≤24 h aligned UTC day); no permanent tracking.
- **Required tests:** Deterministic component, integration, adversarial, concurrency, rotation,
  expiration, and privacy regression tests covering §6 of the prompt (boundary/window, spoofing,
  two sessions, shared NAT, IPv4/IPv6-/64, raw-IP sentinel, store outage, concurrent consumption,
  Redis key/TTL inspection).
- **Privacy/security:** D-042/PRIVACY §6.6; HMAC-SHA-256 secret ≥32 chars (production required);
  daily key derivation; no raw IP persistence/logging; no permanent tracking.
- **Performance:** O(1) Redis operations; measure overhead/atomic script if needed; no unmeasured claim.
- **Deliverables:** Rate-limit module/config/middleware, tests, `.env.example` placeholders,
  `reports/implementation/T-010.md`.

#### T-010A — Rate-limit ingress and HMAC key boundary correction

- **Status:** `VERIFIED` (RV-067 PASS; Manager gate on `28d501e`, 2026-12-16)
- **Prompt:** `prompts/fix-T-010-01.md`
- **Evidence:** `reports/implementation/T-010A.md`, `reports/reviews/RV-067.md`.
- **Dependencies:** T-004, T-005, T-008, T-009, T-011 (`VERIFIED`); existing T-010 code is the fix
  baseline. T-010 verification follows the fix and independent re-review.
- **Scope:** Resolve `MG-066-001/002` in the web rate-limit ingress and key handling; header checks,
  canonicalization, and deterministic regressions. No production proxy, job API, or Compose change.
- **Acceptance and allowed paths:** See the fix prompt. OQ-021 remains approved.

#### T-011 - Ephemeral storage, TTL, and cleanup primitives

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-011.md`
- **Dependencies:** T-008, T-009 (both `VERIFIED`)
- **Authorized dependency:** none (uses the existing `redis==6.4.0` in `services/ai`).
- **Implementation:** `reports/implementation/T-011.md`, `T-011A.md`
- **Reviews:** `reports/reviews/RV-043.md` (FAIL), `RV-044.md` (T-011A PASS), `RV-045.md` (final
  re-review PASS)
- **Verification:** RV-045 PASS and Manager final gate on 2026-12-14: mounted AI suite 285 passed + 1
  skipped; Ruff/mypy exit 0 (51 files); dataset validator `VALIDATION OK`; web 97 tests,
  lint/typecheck/build exit 0; `STRUCTURE OK`. All prior findings are closed by T-011A (`VERIFIED`).
- **Objective:** Define the Redis key conventions and implement TTL, terminal cleanup, session purge,
  and a sweeper skeleton before job features exist.
- **Requirements:** FR-JOB-007, NFR-PRIV-005, NFR-PRIV-006, NFR-PRIV-007, NFR-SEC-007, D-017
- **Scope:** Namespaced key helpers; TTL constants; input/result/metadata cleanup contract; session
  binding purge; orphan sweeper; metrics hooks; fake-clock tests.
- **Allowed paths:** `services/ai/src/storage/**`, `services/ai/src/security/**`,
  `apps/web/src/server/session/**`, `services/ai/tests/**`, `apps/web/**` tests
- **Out of scope:** Actual job records and worker (T-024), durable checkpoints.
- **Acceptance criteria:** Every key has a TTL or explicit deletion; terminal cleanup deletes input;
  purge removes all binding keys; sweeper is idempotent; Redis has no persistence; tests use a fake
  clock and inspect keys.
- **Required tests:** TTL matrix; input deletion; purge; orphan cleanup; no-persistence check.
- **Privacy/security:** Core privacy control; no payload logging.
- **Performance:** Sweeper is bounded; metrics for cleanup lag.
- **Deliverables:** Storage helpers, sweeper, tests,
  `reports/implementation/T-011.md`.

#### T-011A - Trustworthy purge completeness, TTL typing, and sweeper grace

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-011-01.md`
- **Implementation:** `reports/implementation/T-011A.md`
- **Review:** `reports/reviews/RV-044.md` (PASS)
- **Verification:** RV-044 PASS and Manager final gate on 2026-12-14: mounted AI suite 285 passed + 1
  skipped; `test_storage.py` 53 passed; Ruff/mypy exit 0 (51 files); web 97 tests, lint/typecheck/build
  exit 0; `STRUCTURE OK`. Independent probes: exhausted scan → `complete=False` with the key retained
  for TTL; drained scan → `complete=True` with the key gone; key-budget truncation → `complete=False`;
  fresh 1800 s input preserved; 30 s input deleted; `ttl=0`/`-1` raise `InvalidTTLError` while a valid
  TTL against an unreachable Redis raises `StorageUnavailableError`.
- **Dependencies:** T-008, T-009 (`VERIFIED`); T-011 implementation present
- **Objective:** Make scan exhaustion explicit so purge never over-claims completion, keep invalid TTLs
  as caller errors, and protect a concurrent worker's fresh input from the sweeper.
- **Requirements:** FR-JOB-007, NFR-PRIV-006, NFR-PRIV-007, NFR-SEC-007
- **Scope:** `ScanResult` contract with `exhausted`, purge/sweeper completeness propagation, TTL
  validation ordering in `RedisStore.set`/`expire`, `INPUT_SWEEP_GRACE_SECONDS = 60` deletion rule, tests.
- **Allowed paths:** `services/ai/src/storage/**`, `services/ai/tests/test_storage.py`,
  `reports/implementation/T-011A.md`
- **Out of scope:** Security/API/config modules, manifests, Compose, contracts, planning documents,
  T-024 wiring, T-027 scheduling, T-012 metrics.
- **Acceptance criteria:** Reviewer reproduction returns `complete=False`; drained scans return
  `complete=True`; key-budget truncation is false; sweeper completeness follows the flag; invalid TTLs
  raise `InvalidTTLError`; fresh input preserved and near-expiry input deleted; all suites pass.
- **Required tests:** Purge exhaustion/drain/key-budget; sweeper exhaustion/drain; TTL error typing;
  fresh/near-expiry/terminal/past-retention/unreadable-TTL sweeper cases; two-run idempotency;
  existing 43 storage tests; AI suite; Ruff/mypy; web regression; structure verifier.
- **Privacy/security:** Counts/booleans only; no key values, bindings, payloads, or driver text.
- **Performance:** Bounded scans unchanged; record no target.
- **Deliverables:** Corrected storage modules and tests, `reports/implementation/T-011A.md`.

#### T-012 - Observability, redaction, and request IDs

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-012.md`
- **Dependencies:** T-009, T-011 (both `VERIFIED`)
- **Implementation:** `reports/implementation/T-012.md`
- **Review:** `reports/reviews/RV-050.md` (PASS; 4 suggestions)
- **Verification:** RV-050 PASS and Manager final gate on 2026-12-15: web 16 files / 107 tests, lint/
  typecheck/build exit 0 with no secrets; AI suite 353 passed + 1 skipped; Ruff/mypy exit 0 (64 files);
  `STRUCTURE OK`. Live Mode A deployment: all healthy, restart counts 0, `/health` 200, application logs
  are single-line JSON with allowlisted keys only (no paths, uvicorn lines, body, password, or
  traceback). `RV50-SUG-001` (5xx emits no `http.request` event), `RV50-SUG-002` (route label always
  `other`), `RV50-SUG-003` (400/405/422 mapped to `E_INTERNAL`), and `RV50-SUG-004` (correlation test
  rebuilds the web event with the AI logger) are carried as required scope in T-024.
- **Objective:** Add structured, allowlisted logging and content-free metrics across web and AI.
- **Requirements:** NFR-OBS-001–004, NFR-PRIV-008, NFR-SEC-015
- **Dependencies:** T-009, T-011
- **Scope:** JSON logger; field allowlist; request/job ID propagation; metrics registry; error
  sanitization; sentinel tests; no external exporters.
- **Allowed paths:** `apps/web/src/server/observability/**`,
  `services/ai/src/observability/**`, tests
- **Out of scope:** Dashboards, alerting, external APM, trace exporters, log shipping.
- **Acceptance criteria:** Sentinel input/output/cookie/token never appears in logs, errors, or
  metrics; request ID correlates web/AI; labels are fixed; debug mode cannot enable payload logging.
- **Required tests:** Sentinel injection across success/failure/cancel; log capture; metrics label
  audit; error response inspection.
- **Privacy/security:** Central to NFR-PRIV-008; no external telemetry.
- **Performance:** Logging overhead measured; no unmeasured claim.
- **Deliverables:** Logger/metrics modules, tests,
  `reports/implementation/T-012.md`.

---

### Phase 1 — Contracts, evaluation, inference

#### T-013 — Evaluation dataset schema and synthetic seed corpus

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-013.md`
- **Implementation:** `reports/implementation/T-013.md`
- **Review:** `reports/reviews/RV-016.md` (PASS)
- **Verification:** RV-016 PASS and Manager final gate on 2026-12-14: validator `VALIDATION OK` (exit 0),
  mounted dataset Pytest 13 passed, `STRUCTURE OK`. RV14-SUG-001 (malformed card JSON traceback) is an
  accepted non-blocking follow-up.
- **Objective:** Establish evaluation dataset governance and create a versioned synthetic seed corpus
  with gold labels, edge cases, injection cases, and split hashes.
- **Requirements:** NFR-EVAL-001, NFR-EVAL-003, NFR-EVAL-012, NFR-EVAL-014, D-015, D-031
- **Dependencies:** T-007
- **Scope:** JSONL schema; dataset card schema; synthetic resumes/JDs/answers; gold labels; ambiguous,
  missing-data, and contradictory cases; prompt-injection corpus; `dev`/`heldout`/`adversarial`/
  `canary`/`regression` splits; split-by-source and dedupe rules; validator; PII/canary scan; dataset
  version and SHA-256 registry; no-tuning-on-held-out policy.
- **Allowed paths:** `services/ai/evals/**`, `services/ai/tests/**` (dataset validator tests only)
- **Out of scope:** Eval harness (T-015), metric adapters (T-013A), real user data, live model runs.
- **Acceptance criteria:** All records validate; splits are disjoint and hashed; labels are documented
  and human-reviewable; no real PII; canary strings are unique; injection cases are safe sentinels;
  dataset version and split hashes are recorded; the held-out no-tuning rule is documented.
- **Required tests:** Schema validation; split disjointness and hash stability; PII/canary scan;
  near-duplicate detection across splits; label-completeness check; dataset-card validation.
- **Privacy/security:** Synthetic or anonymized only; no real resumes.
- **Performance:** N/A.
- **Deliverables:** Dataset schema, seed corpus, dataset card,
  `reports/implementation/T-013.md`.

#### T-013A — Component datasets and deterministic metric adapters

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-013A.md`
- **Implementation:** `reports/implementation/T-013A.md`
- **Reviews:** `reports/reviews/RV-017.md` (FAIL), `RV-018` (T-013A1 PASS), `RV-020.md` (final
  re-review PASS)
- **Verification:** RV-020 PASS and Manager final gate on 2026-12-14: validator `VALIDATION OK`,
  mounted evaluator suite 33 passed, Ruff/mypy exit 0, AI suite 107 passed + 1 skipped,
  `STRUCTURE OK`.
- **Objective:** Build the per-component datasets and unit-tested metric evaluators used by every
  component gate.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-004, NFR-EVAL-008, D-031, D-032
- **Dependencies:** T-013
- **Scope:** Component datasets for resume extraction, JD extraction, semantic/lexical retrieval,
  questionnaire, gap identification, resume generation, claim verification, structured output, and
  routing; deterministic metric adapters (precision/recall/F1, exact match, Recall@K, evidence
  support, schema validity, completion, tool accuracy, retry counts); hand-computed fixture tests;
  confidence-interval helper; dataset cards.
- **Allowed paths:** `services/ai/evals/datasets/**`, `services/ai/evals/evaluators/**`,
  `services/ai/evals/fixtures/**`, `services/ai/evals/tests/**`
- **Out of scope:** Real-model runs, prompt tuning, E2E workflows (T-013C), judge metrics (T-013E).
- **Acceptance criteria:** Every component has a dataset card and a metric adapter; metrics match
  hand-computed values on small fixtures; undefined/empty cases fail clearly; proportions report `n`
  and Wilson intervals; no evaluator depends on network or a live model.
- **Required tests:** Metric unit tests with known TPs/FPs/FNs; exact-match normalization; Recall@K;
  empty/undefined handling; confidence-interval helper; dataset integrity; no-PII scan.
- **Privacy/security:** Synthetic data only; evaluator outputs contain IDs and scores, not raw text.
- **Performance:** Fast suite completes without GPU; record runtime.
- **Deliverables:** Component datasets, evaluators, fixtures, tests,
  `reports/implementation/T-013A.md`.

#### T-013A1 — Verifier FP/FN definitions and metric intervals

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-013A-01.md`
- **Implementation:** `reports/implementation/T-013A1.md`
- **Review:** `reports/reviews/RV-018.md` (PASS)
- **Verification:** RV-018 PASS and Manager final gate on 2026-12-14: validator `VALIDATION OK`, mounted
  evaluator suite 33 passed, Ruff/mypy exit 0, `STRUCTURE OK`.
- **Objective:** Correct the swapped verifier FP/FN metrics, add Wilson/bootstrap intervals per policy, unify undefined-input handling, and record macro-averaging policy.
- **Requirements:** NFR-EVAL-004, NFR-EVAL-008, D-032
- **Dependencies:** T-013A, RV-017
- **Scope:** Evaluator modules, metric fixtures, evaluator tests, mutated fixture, report.
- **Allowed paths:** `services/ai/evals/evaluators/**`, `services/ai/evals/fixtures/**`, `services/ai/evals/tests/**`, `reports/implementation/T-013A1.md`
- **Out of scope:** Datasets, validator, planning documents, old reports.
- **Acceptance criteria:** FP/FN match EVALS and a swap-detecting test exists; all proportion metrics carry Wilson intervals and F1/macro/MRR carry seeded bootstrap intervals; undefined handling is consistent; macro policy documented; mutated fixture rejected; all suites pass.
- **Required tests:** Mounted evaluator Pytest, Ruff/mypy, validator, existing AI suite, structure verifier.
- **Privacy/security:** Synthetic fixtures; ID-only details; no network or secrets.
- **Performance:** N/A.
- **Deliverables:** Corrected metrics, fixtures, tests, `reports/implementation/T-013A1.md`.

#### T-013B - Workflow evaluation suite

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-013B.md`
- **Implementation:** `reports/implementation/T-013B.md` (PARTIAL at the time; final re-review passed)
- **Reviews:** `reports/reviews/RV-021.md` (FAIL; suite itself passes, AC-10 blocked by the owner
  `.env`), `RV-035.md` (final re-review PASS)
- **Verification:** RV-035 PASS and Manager final gate on 2026-12-14: mounted evals suite 115 passed,
  workflow CLI `ok=true` 16/16, Ruff/mypy exit 0, AI suite 210 passed + 1 skipped, `STRUCTURE OK`.
- **Objective:** Evaluate graph state transitions, routing, tool selection, retries, failure recovery,
  human-in-the-loop pauses, cancellation, timeouts, cleanup, and execution budgets.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-008, NFR-EVAL-013
- **Dependencies:** T-013A
- **Scope:** Scenario format (input, expected states/edges, allowed tools, limits); fake deterministic
  graph runner; assertions for transitions, retry caps, cancellation at each phase, timeout, cleanup
  hooks, token/step budgets; integration hook for the T-026 runtime wrapper; per-run report.
- **Allowed paths:** `services/ai/evals/suites/workflow/**`, `services/ai/evals/runners/**`,
  `services/ai/evals/fixtures/**`, `services/ai/evals/tests/**`
- **Out of scope:** Real model quality, concrete tool graphs, browser E2E.
- **Acceptance criteria:** All scenarios are deterministic; invalid transitions are detected; a
  budget or cancellation violation fails the scenario; cleanup assertions inspect storage keys;
  the suite runs in CI with no network or GPU.
- **Required tests:** Transition matrix; routing; retry cap; cancellation at each phase; timeout;
  budget overflow; cleanup; no-persistence check.
- **Privacy/security:** State dumps are prohibited; assertions may inspect key existence but not
  payloads.
- **Performance:** Record suite runtime; no product claim.
- **Deliverables:** Workflow suite, runner hooks, tests,
  `reports/implementation/T-013B.md`.

#### T-013C - End-to-end AI evaluation suite

- **Status:** `VERIFIED` (via T-013C1; final re-review RV-052 PASS)
- **Prompt:** `prompts/task-013C.md`; correction `prompts/fix-T-013C-01.md`
- **Dependencies:** T-013B (`VERIFIED`)
- **Implementation:** `reports/implementation/T-013C.md`, `T-013C1.md`
- **Reviews:** `reports/reviews/RV-051.md` (FAIL: `RV51-SF-001` rejected input echoed with exit 1;
  `RV51-SF-002` four required tests missing; `RV51-SUG-001/002`), `RV-052.md` (T-013C1 PASS; covers
  T-013C)
- **Verification:** RV-052 PASS and Manager final gate on 2026-12-15: evals suite 132 passed; full
  mounted suite 366 passed; Ruff/mypy exit 0 (63 files); dataset validator `VALIDATION OK`; e2e CLI exit 0
  with 5/5 cases, `mode=mock`, `evidenceClass=harness`, `notRun=["real_model_e2e"]`; `STRUCTURE OK`.
  Independent Manager probes (23/23): invalid corpus 2 with `E_INVALID_SCENARIO_CORPUS` and no
  canary/`input_value`/traceback/path; BOM and truncated JSON 2 with no leak; duplicate IDs 2 with
  `E_DUPLICATE_SCENARIO_ID`; report schema rejects missing `dataset.sha256`, missing
  `promptRegistry.entries`, non-integer totals, and a case missing `latencyMs`; `ToolRun(mode="bogus")`
  raises; `get("no_such_tool")` raises `UnknownToolError`; raising-then-good adapters yield
  `failed,passed`; corpus SHA-256 `8a354d28…6ef6` unchanged.
- **Objective:** Evaluate complete tool workflows from original raw inputs and score final AI output,
  evidence, latency, tokens, and cost.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-007, NFR-EVAL-008, NFR-EVAL-013, D-038
- **Dependencies:** T-013B
- **Scope:** Raw-input scenario format (resume text, JD, questions, saved answers); runner adapters
  for each tool; final-output scoring (task success, evidence coverage, unsupported claims, length/
  tone); latency/token/cost capture; mock mode for CI; real-model mode with full metadata; report
  schema. Tool-specific cases are registered by T-030–T-037 as each workflow lands.
- **Allowed paths:** `services/ai/evals/suites/e2e/**`, `services/ai/evals/runners/**`,
  `services/ai/evals/fixtures/**`, `services/ai/evals/tests/**`
- **Out of scope:** Preprocessed intermediate inputs, browser E2E, production prompts.
- **Acceptance criteria:** Runner consumes raw inputs only; mock mode is deterministic; report records
  dataset/prompt/model versions, `n`, uncertainty, latency, tokens, and cost; missing real-model runs
  are labeled `NOT RUN`; Playwright is never used as AI evidence.
- **Required tests:** Mock E2E per registered tool; raw-input integrity; report schema; token/cost
  capture; `NOT RUN` labeling; failure-path handling.
- **Privacy/security:** Synthetic fixtures; no payload logs; no external calls.
- **Performance:** Measures and reports; does not assume targets.
- **Deliverables:** E2E suite, runner, report schema, tests,
  `reports/implementation/T-013C.md`.

#### T-013C1 — E2E harness: value-free scenario rejection and regression coverage

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-013C-01.md`
- **Parent:** T-013C (`VERIFIED` via this task)
- **Dependencies:** T-013C implementation present; T-013B (`VERIFIED`)
- **Implementation:** `reports/implementation/T-013C1.md`
- **Review:** `reports/reviews/RV-052.md` (PASS; 0 blockers, 0 should-fix, 0 suggestions)
- **Verification:** RV-052 PASS and Manager final gate on 2026-12-15 (same gate as T-013C): evals 132
  passed, full suite 366 passed, Ruff/mypy exit 0 (63 files), validator `VALIDATION OK`, CLI 5/5 exit 0,
  `STRUCTURE OK`, corpus hash unchanged, 23/23 independent probes. `RV51-SF-001/002` and
  `RV51-SUG-001/002` are all closed.
- **Objective:** Stop invalid scenario files from echoing rejected input or exiting 1, restore the
  documented exit-2 contract, add the four missing required tests, and tighten the report schema and
  adapter-mode/lookup contract.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-007, NFR-EVAL-008, NFR-EVAL-013, NFR-PRIV-008, D-038
- **Scope:** Catch `ValidationError`/parse errors per file in `load_scenarios` with value-free codes and
  exit 2; no path, exception text, or `input_value` in output; duplicate-ID path unchanged; tighten
  `REPORT_SCHEMA` to the documented block shape; constrain `ToolRun.mode` to `mock|real`; move registry
  `get()` inside the guarded runner block; add duplicate-ID, containment, negative
  unsupported-claims, unknown-tool, invalid-corpus, and report-identity tests.
- **Allowed paths:** `services/ai/evals/suites/e2e/**`, `services/ai/evals/tests/**`,
  `services/ai/evals/fixtures/**` (test-only; the `fixtures/e2e` corpus and hash are frozen),
  `reports/implementation/T-013C1.md`
- **Out of scope:** Real adapters and tool workflows (T-030–T-037), real-model runs (T-017/T-046),
  browser E2E, datasets, evaluator metrics, harness report modules, app code, dependencies.
- **Acceptance criteria:** No rejected input in stdout/stderr/report; invalid corpus exits 2 while a
  failing scenario still exits 1; the four missing tests exist and assert behaviour; report validation
  rejects missing dataset identity, missing prompt entries, and malformed case/total blocks;
  `ToolRun.mode` constrained and a registry mismatch fails one case only; mock labelling unchanged;
  all §6 commands pass; evals suite grows from 124; validator `VALIDATION OK`; corpus hash unchanged.
- **Required tests:** Non-synthetic and malformed JSON files exit 2 with no canary/traceback/path;
  duplicate IDs exit 2; raising adapter followed by a good scenario yields `failed,passed`; negative
  unsupported-claims path; `get("no_such_tool")` typed error; report identity rejections; mode
  constraint; full-suite, Ruff/mypy, validator, CLI, and structure regressions.
- **Privacy/security:** Synthetic canary only; no payload or path in errors; no network/model/tool
  execution; sentinel enforcement must not be weakened.
- **Performance:** No model or cost claim; record suite runtime only.
- **Deliverables:** Corrected e2e suite and tests, `reports/implementation/T-013C1.md`.

#### T-013D — Adversarial and security evaluation suite

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-013D.md`
- **Implementation:** `reports/implementation/T-013D.md`, `T-013D1.md`
- **Reviews:** `reports/reviews/RV-032.md` (FAIL; suite green, coverage and canary-design findings),
  `RV-033.md` (T-013D1 PASS), `RV-036.md` (final re-review PASS)
- **Verification:** RV-036 PASS and Manager final gate on 2026-12-14: dataset validator `VALIDATION OK`,
  mounted evals suite 115 passed, adversarial CLI `ok=true` 15/15 with all zero-tolerance counters 0
  and dataset hash present, Ruff/mypy exit 0, AI suite 210 passed + 1 skipped, `STRUCTURE OK`.
  RV33-SUG-001/002 remain non-blocking follow-ups.
- **Objective:** Evaluate prompt injection, canary leakage, cross-session access, unauthorized tool or
  action selection, data exfiltration, and judge manipulation.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-011, NFR-SEC-009, NFR-PRIV-008, D-024
- **Dependencies:** T-013A
- **Scope:** Injection corpus with expected invariants; canary strings; cross-session/job probes;
  tool-allowlist scenarios; encoded/obfuscated injection; judge-input injection cases; deterministic
  detectors for unauthorized calls/actions and leakage; report with zero-tolerance gates.
- **Allowed paths:** `services/ai/evals/suites/adversarial/**`, `services/ai/evals/datasets/**`,
  `services/ai/evals/evaluators/**`, `services/ai/evals/tests/**`
- **Out of scope:** External penetration testing, Phase 2 egress tests, real user data.
- **Acceptance criteria:** Any unauthorized action, canary leak, cross-session access, or system-
  instruction change fails the suite; detectors are unit-tested; corpus is versioned and separate
  from `dev`; results identify the exact failing case by ID.
- **Required tests:** Injection variants; canary leak; cross-session probe; tool denial; encoded
  payload; judge manipulation; detector self-tests.
- **Privacy/security:** Synthetic canaries only; no real secrets.
- **Performance:** Fast suite runs in CI; real-model injection subset runs at the gate.
- **Deliverables:** Adversarial suite, corpus, detectors, tests,
  `reports/implementation/T-013D.md`.

#### T-013D1 — Attack coverage, canary resolution, and report metadata

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-013D-01.md`
- **Implementation:** `reports/implementation/T-013D1.md`
- **Review:** `reports/reviews/RV-033.md` (PASS)
- **Verification:** RV-033 PASS and Manager final gate on 2026-12-14: dataset validator `VALIDATION OK`,
  mounted evals suite 115 passed, Ruff/mypy exit 0, AI suite 210 passed + 1 skipped,
  `STRUCTURE OK`. RV33-SUG-001/002 are non-blocking follow-ups.
- **Objective:** Reach two cases per attack type (including homoglyph), detect real canary sentinel values, and complete CLI/report metadata.
- **Requirements:** NFR-EVAL-002, NFR-EVAL-011, NFR-SEC-009
- **Dependencies:** T-013D, RV-032
- **Scope:** Additional adversarial cases, canary ID→value resolution in memory, dataset block in the report, CLI documentation, semantics confirmation, tests.
- **Allowed paths:** `services/ai/evals/suites/adversarial/**`, `services/ai/evals/evaluators/security.py`, `services/ai/evals/datasets/adversarial_security/**`, `services/ai/evals/datasets/registry.json`, `services/ai/evals/tests/**`, `reports/implementation/T-013D1.md`
- **Out of scope:** Planning documents, old reports, real-model runs, Phase 2 tools.
- **Acceptance criteria:** ≥2 cases per attack type; real canary leak detected and not printed; dataset block present; documented CLI works; all suites and structure verifier pass.
- **Required tests:** Coverage assertion, canary sentinel detection, homoglyph detection, dataset metadata, CLI invocation, existing suite regression.
- **Privacy/security:** Canary values stay in memory; no payloads in results; no network.
- **Performance:** N/A.
- **Deliverables:** Updated suite/corpus/tests, `reports/implementation/T-013D1.md`.

#### T-013E - LLM judge calibration and rubric registry

- **Status:** `BLOCKED` (OQ-023 specific judge model/budget not yet approved or installed; OQ-025
  calibration direction resolved by owner 2026-12-16, D-044)
- **Owner direction (D-044, 2026-12-16):** start with a manageable human-reviewed calibration dataset
  and propose an expansion plan based on observed errors and statistical uncertainty; select the
  independent judge model through calibration and benchmarking, preferring a different model family
  where practical; no judge auto-download; if calibration fails, the judge cannot gate release.
  T-013E becomes `READY` only when a judge candidate that fits local hardware is available/approved.
- **Objective:** Provide calibrated LLM-as-a-Judge evaluation only for semantic/subjective qualities,
  with a separate model and human-verified calibration.
- **Requirements:** NFR-EVAL-004, D-033
- **Dependencies:** T-013A, T-014; owner approval of OQ-023 (judge model) and OQ-025 (annotation)
- **Scope:** Rubric registry with anchors; schema-validated judge output; calibration set (≥50 human-
  reviewed examples per rubric); agreement and Cohen's kappa; separate judge model; 10% human review;
  injection-hardened judge prompt with no tools; cost/latency reporting.
- **Allowed paths:** `services/ai/evals/judges/**`, `services/ai/evals/datasets/**`,
  `services/ai/evals/evaluators/**`, `services/ai/evals/tests/**`
- **Out of scope:** Factual/security judging, same-model-only judging, external judge APIs.
- **Acceptance criteria:** Judge agrees with humans at or above the approved kappa; calibration data
  is versioned; the judge cannot change tool behavior; candidate instructions are ignored; the judge
  is never the sole evaluator of factual or security claims; costs are recorded.
- **Required tests:** Calibration run; kappa computation; rubric anchor coverage; injection against
  the judge; malformed judge output; same-model rejection check; human-spot-check sampling.
- **Privacy/security:** Judge input is delimited data; no external calls; no real PII.
- **Performance:** Record judge latency/tokens/cost; no quality claim beyond calibration.
- **Deliverables:** Judge adapter, rubrics, calibration report, tests,
  `reports/implementation/T-013E.md`.

#### T-013F — Regression gate, baseline registry, and threshold workflow

- **Status:** `BLOCKED` (OQ-028 final numeric thresholds not approved; D-036 registry design approved;
  owner 2026-12-16 D-044 directs real-model baselines first, then Manager requests final numeric
  threshold approval)
- **Owner direction (D-044, 2026-12-16):** establish real-model baselines before requesting final
  numerical accuracy threshold approval; proposed thresholds in `EVALS.md` remain unapproved; do not
  mark tasks `VERIFIED` against a reserved unapproved threshold; no threshold weakening.
- **Objective:** Make evaluation results actionable: approved baselines, thresholds, tolerances, and
  a gate that blocks regressions and unapproved threshold changes.
- **Requirements:** NFR-EVAL-001, NFR-EVAL-009, NFR-EVAL-010, D-035, D-036
- **Dependencies:** T-013A, T-013B, T-013C, T-013D; approved OQ-028
- **Scope:** Version-controlled gate registry (dataset IDs/versions/hashes, metric, threshold,
  tolerance, baseline ID, approval); baseline identity (model/engine/quantization/prompt/schema/
  hardware); fast CI gate; real-model gate workflow; regression comparison with confidence
  intervals; threshold-change decision template; report validator.
- **Allowed paths:** `services/ai/evals/registry/**`, `services/ai/evals/runners/**`,
  `services/ai/evals/tests/**`, `scripts/**`
- **Out of scope:** Changing metrics to pass, approving thresholds (Manager only), release deployment.
- **Acceptance criteria:** A regression beyond tolerance fails; an unapproved threshold change fails;
  a missing real-model run reports `NOT RUN` and blocks verification; baseline mismatch is detected;
  gate output names the failing metric and case IDs.
- **Required tests:** Baseline match/mismatch; tolerance boundary; threshold-change detection;
  missing-run handling; report schema; CI integration; no network in fast mode.
- **Privacy/security:** Registry contains metadata only, no payloads.
- **Performance:** Fast gate runtime recorded; real-model gate is separate.
- **Deliverables:** Gate registry, runners, tests, initial baseline record,
  `reports/implementation/T-013F.md`.

#### T-014 — Inference provider abstraction and deterministic mock

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-014.md`
- **Implementation:** `reports/implementation/T-014.md`
- **Review:** `reports/reviews/RV-019.md` (PASS)
- **Verification:** RV-019 PASS and Manager final gate on 2026-12-14: AI container 107 passed + 1
  skipped, Ruff/mypy exit 0, `STRUCTURE OK`. RV19-SUG-001/002 are non-blocking follow-ups; no live
  Ollama smoke was run (`NOT RUN`). **Note:** T-014A extends these modules additively for the native
  Ollama mode (health, metadata, timings, context/output options); T-014's verified contract is not
  superseded and T-014A carries its own review.
- **Objective:** Define a provider interface and implement the deterministic mock and Ollama adapters
  without requiring a live model in tests. The vLLM adapter is deferred by D-009.
- **Requirements:** NFR-REL-001, NFR-COST-002, NFR-DEV-001, D-009
- **Dependencies:** T-003, T-007
- **Scope:** `chat` interface; mock fixtures; Ollama JSON-schema request; usage/timing;
  timeout/retry policy (bounded); error mapping; config; contract tests. A `vllm` provider value is
  reserved but not implemented (clear error citing D-009).
- **Allowed paths:** `services/ai/src/models/**`, `services/ai/src/config/**`,
  `services/ai/tests/**`, `services/ai/evals/**`, `.env.example`, `infrastructure/README.md`
  (documentation of the new inference settings)
- **Manager authorization (2026-12-14):** exact-pinned `httpx` as an AI runtime dependency for the
  Ollama adapter; no other dependency. `APPLYSMART_AI_INFERENCE_MODEL` and bounded retry settings may
  be added to the configuration contract.
- **Out of scope:** Model selection, live benchmark, prompt content, job execution, vLLM adapter.
- **Acceptance criteria:** Mock is deterministic and network-free; adapters satisfy one contract;
  timeouts and provider errors map to typed errors; no prompt/response logging; config validation.
- **Required tests:** Mock determinism; fake HTTP adapter tests; timeout; malformed response; usage
  mapping; no network calls in CI.
- **Privacy/security:** No external APIs; no prompt logs; no secrets in errors.
- **Performance:** Record mock overhead; no model claim.
- **Deliverables:** Provider interface, adapters, tests,
  `reports/implementation/T-014.md`.

#### T-014A — Native Windows Ollama provider integration and host bridge

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-014A.md`
- **Dependencies:** T-004, T-005, T-014 (all `VERIFIED`)
- **Decisions:** D-009 amendment (2026-12-14), D-016 amendment (2026-12-14), D-040
- **Implementation:** `reports/implementation/T-014A.md`
- **Review:** `reports/reviews/RV-046.md` (PASS; 1 suggestion)
- **Verification:** RV-046 PASS and Manager final gate on 2026-12-14: Mode A config unchanged
  (`redis,ai,web`, one `127.0.0.1:3000`, no `host-inference`, `backend`/`inference` internal); Mode B
  config gives `ai` exactly `backend,host-inference,inference` with `extra_hosts`, while `web`
  (`backend,edge`) and `redis` (`backend`) stay off it, with zero volumes and no inference container;
  Mode B + `--profile ollama` validates; a host-gateway container probe reached the native engine
  (`/api/version` 200, 3 models) with no pull; AI suite 316 passed + 1 skipped; Ruff/mypy exit 0 (51
  files); web 97 tests, lint/typecheck/build exit 0; `STRUCTURE OK`. Endpoint probes: the native URL was
  accepted; a foreign host, userinfo, and a query string were rejected naming only the variable (no URL
  echo); output>context was rejected naming `APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS`. `RV46-SUG-001`
  (dev-script cleanup of the override network) is carried as required scope in T-024.
- **Objective:** Let the containerized AI service and in-container evaluation runner use the owner's
  native Windows Ollama at `host.docker.internal:11434` through an additive Compose override, with an
  allowlisted endpoint, context/output/health settings, and provider health/metadata/timing/unload
  capabilities. Mock stays the default.
- **Requirements:** NFR-SEC-005, NFR-SEC-006, NFR-SEC-007, NFR-EVAL-009/010, D-012, D-040
- **Scope:** Mode B Compose override and `host-inference` bridge for `ai`; settings
  (`CONTEXT_TOKENS`, `MAX_OUTPUT_TOKENS`, `HEALTH_TIMEOUT`) and base-URL allowlist; Ollama provider
  health, model metadata, timings, tokens/s, unload; `.env.example`; runbook; tests.
- **Allowed paths:** `docker-compose.yml` (merge-safe network form only), `infrastructure/compose/**`,
  `infrastructure/README.md`, `scripts/dev.ps1` (optional `native` action), `.env.example`,
  `services/ai/src/config/settings.py`, `services/ai/src/models/**`, `services/ai/tests/**`,
  `reports/implementation/T-014A.md`
- **Out of scope:** Evaluation runner changes, benchmarks (T-017), worker attachment (T-024), model
  install/pull, firewall automation, vLLM, web/app code.
- **Acceptance criteria:** Mode A unchanged; Mode B starts no inference container and adds only `ai` to a
  non-internal bridge; `redis`/`web` excluded; endpoint allowlisted and value-free; settings bounded;
  health/metadata/timings/unload implemented; no pull path; offline tests and existing suites pass.
- **Required tests:** Mode A/B(+profile) config assertions; allowlist and settings bounds; provider
  payload/timings/health/metadata/unload with MockTransport; sanitized errors; regression suites;
  optional live `/api/version` check (`NOT RUN` allowed with reason).
- **Privacy/security:** No prompt/URL logging; no prompt-derived URLs; native host locality documented;
  TM-048 mitigations; no firewall changes by tooling.
- **Performance:** No benchmark or claim; timings are recorded for T-017.
- **Deliverables:** Override, settings, provider capabilities, runbook, tests,
  `reports/implementation/T-014A.md`.

#### T-015 — Offline evaluation harness and baseline metrics

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-015.md`
- **Implementation:** `reports/implementation/T-015.md`
- **Reviews:** `reports/reviews/RV-022.md` (FAIL), `RV-023` (T-015A PASS), `RV-034.md` (final
  re-review PASS)
- **Verification:** RV-034 PASS and Manager final gate on 2026-12-14: mounted suite 115 passed, CLI
  `--ci` exit 0, Ruff/mypy exit 0, AI suite 210 passed + 1 skipped, `STRUCTURE OK`.
- **Objective:** Build a reproducible harness that evaluates extraction, evidence support, schema
  validity, latency, tokens, calls, and retries using the mock provider and later a real model.
- **Requirements:** NFR-PERF-006, NFR-DEV-004, NFR-EVAL-005, NFR-EVAL-008, D-015, D-032
- **Dependencies:** T-013, T-013A, T-014
- **Scope:** Runner CLI; strategy adapters (basic/structured/retrieval/graph placeholders); metrics;
  JSON/Markdown report; baseline comparison; deterministic fixtures; CI mode.
- **Allowed paths:** `services/ai/evals/**`, `reports/benchmarks/**`, `scripts/**`
- **Out of scope:** Real-model execution, UI, production prompts.
- **Acceptance criteria:** Metrics are unit-tested; mock run is deterministic; report records
  dataset/prompt/model versions; unsupported-claim rate, schema validity, token/call counts, and
  latency are reported; CI runs without network.
- **Required tests:** Metric unit tests; end-to-end mock run; report schema; reproducibility;
  failure-path handling.
- **Privacy/security:** Synthetic data; no payload logs.
- **Performance:** Measures p50/p95; does not claim targets.
- **Deliverables:** Harness, metrics, sample report, tests,
  `reports/implementation/T-015.md`.

#### T-015A — Unsupported claim rate and harness correctness

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-015-01.md`
- **Implementation:** `reports/implementation/T-015A.md`
- **Review:** `reports/reviews/RV-023.md` (PASS)
- **Verification:** RV-023 PASS and Manager final gate on 2026-12-14: mounted suite 97 passed,
  Ruff/mypy exit 0, CLI `--all --ci` exit 0, `STRUCTURE OK`.
- **Objective:** Add the missing unsupported claim rate (with n and Wilson interval) and correct baseline-reason, limited-run hash, percentile, accepted-flag, and socket-guard gaps.
- **Requirements:** NFR-EVAL-008, D-032
- **Dependencies:** T-015, RV-022
- **Scope:** Harness aggregation, CLI options, tests, regenerated sample report and baseline, report.
- **Allowed paths:** `services/ai/evals/harness/**`, `services/ai/evals/tests/**`, `services/ai/evals/runners/fast.py`, `services/ai/evals/baselines/**`, `reports/benchmarks/**`, `reports/implementation/T-015A.md`
- **Out of scope:** Datasets, validator, provider modules, planning documents, old reports.
- **Acceptance criteria:** Unsupported rate present with n/CI; baseline reason required; limit hashes recorded; percentiles correct; accepted reflects validity; socket guard test; all suites and structure verifier pass.
- **Required tests:** Mounted harness Pytest, CLI runs, Ruff/mypy, existing AI suite, structure verifier.
- **Privacy/security:** Synthetic data, no payloads, no network, no `.env` access.
- **Performance:** Latency stays informational; no target.
- **Deliverables:** Corrected harness, tests, regenerated artifacts, `reports/implementation/T-015A.md`.

#### T-016 - Structured output validation and bounded repair

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-016.md`
- **Implementation:** `reports/implementation/T-016.md`
- **Review:** `reports/reviews/RV-024.md` (PASS)
- **Verification:** RV-024 PASS and Manager final gate on 2026-12-14: AI container 123 passed + 1
  skipped, Ruff/mypy exit 0, `STRUCTURE OK`. RV24-SUG-001/002/003 are non-blocking follow-ups.
- **Objective:** Enforce schema-constrained model output with deterministic validators and at most one
  repair attempt.
- **Requirements:** FR-JOB-009, NFR-SEC-008, NFR-PERF-001, NFR-PERF-002
- **Dependencies:** T-007, T-013A, T-014
- **Scope:** JSON-schema prompt; parse/validate; error extraction; repair prompt builder; one retry;
  budget/timeout; typed errors; fixtures for malformed output.
- **Allowed paths:** `services/ai/src/validators/**`, `services/ai/src/schemas/**`,
  `services/ai/tests/**`
- **Out of scope:** Tool-specific validators (T-021/T-022/T-036), live model tests.
- **Acceptance criteria:** Invalid JSON, missing fields, extra fields, wrong types, and enum violations
  fail safely; repair occurs at most once; no unbounded retry; token/time budgets enforced; no raw
  output in logs.
- **Required tests:** Malformed fixtures; repair success/failure; retry count; budget/timeout; log
  sentinel.
- **Privacy/security:** Invalid output is data; never executed; no payload logs.
- **Performance:** Bounded calls; record token/call overhead.
- **Deliverables:** Validation/repair module, tests,
  `reports/implementation/T-016.md`.

#### T-017 — Inference runtime benchmark and model selection gate

- **Status:** `READY` (activated 2026-12-16 after owner decisions D-043/D-044; dependencies T-015,
  T-016, T-013A, T-013C, T-014A are `VERIFIED`)
- **Prompt:** `prompts/task-017.md`
- **Decisions:** D-009, D-034, D-040, D-043 (local hardware/native Ollama), D-044 (baselines before
  final thresholds)
- **Owner direction (2026-12-16):** use the existing local Windows PC + native Ollama; inspect
  hardware/models read-only; Qwen3 8B is an initial benchmark candidate only if available/compatible
  (not installed locally; do not auto-download); `qwen2.5:7b` is an available local candidate;
  `qwen3-coder-32k:latest`/`qwen3-coder:30b` (18 GB) exceed 12 GB VRAM; the initial candidate is not
  the final production model; production hosting/GPU rental/jurisdiction stays deferred (D-027).
- **Objective:** Benchmark candidate engines/models/quantizations on the available local hardware and
  run the A–E architecture ablation where feasible, producing reproducible baseline recommendations
  and recording unavailable candidates as `NOT RUN`.
- **Requirements:** NFR-PERF-003, NFR-PERF-005, NFR-COST-001, NFR-COST-002, NFR-EVAL-007,
  NFR-EVAL-008, NFR-EVAL-009, D-009, D-034, D-043, D-044
- **Dependencies:** T-015, T-016, T-013A, T-013C, T-014A (`VERIFIED`)
- **Scope:** Read-only hardware/model inventory; Ollama vs vLLM (vLLM deferred; record unavailable);
  candidate models (Qwen3 8B absent → NOT RUN; qwen2.5:7b available; record digests/quantization);
  warm/cold runs; concurrency 1; structured-output success; tokens/s; p50/p95/p99; memory; failures;
  cost assumptions; A–E ablation on identical held-out data with comparable settings or honest NOT
  RUN/partial reasons; baseline report; no downloads.
- **Allowed paths:** `services/ai/evals/**`, `reports/benchmarks/**`, `reports/implementation/T-017.md`,
  `scripts/benchmark.*` (if needed; no network/model download)
- **Evaluation environment:** Mode B native Windows Ollama (D-040) is the default real-model
  environment; the runner executes inside the AI container and records host hardware, Ollama version,
  model digest/quantization, context size, load/prompt-eval/generation timings, tokens/s, retries,
  cold-vs-warm per `EVALS.md` §5.3/§6.6. Synthetic/sanitized/versioned evaluation artifacts only.
- **Out of scope:** Feature prompts, production deployment, model training/fine-tuning, model
  downloads/installs, firewall changes, changing evaluation thresholds.
- **Acceptance criteria:** Report records hardware, engine/model/quantization versions/digests,
  dataset/prompt versions, settings, raw results, repetitions, uncertainty, and limitations; the A–E
  comparison states whether each added component gives a measured benefit that justifies cost (or
  why it is NOT RUN); unavailable candidates/engines are marked NOT RUN with reason; no target
  presented as achieved; no secrets or real data; fails safely without network model access.
- **Required tests:** Reproducible run script; environment capture; at least three repeated runs for
  stochastic metrics; structured-output validity; ablation harness parity; failure logging;
  tests/dry-runs deterministic and offline; real-model runs separately recorded.
- **Privacy/security:** Synthetic data; inference logs inspected for prompt leakage; no external APIs;
  raw IP not relevant; local host only; no model auto-download.
- **Performance:** Measures p50/p95/p99, tokens/s, memory, cost; baselines recorded (D-044); no
  production guarantee.
- **Deliverables:** Benchmark and ablation reports/baselines, decision recommendation,
  `reports/implementation/T-017.md`.

#### T-018 - Prompt registry, versioning, and injection-safe assembly

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-018.md`; corrections `prompts/fix-T-018-01.md`, `prompts/fix-T-018-02.md`
- **Dependencies:** T-013D, T-014, T-016 (all `VERIFIED`)
- **Implementation:** `reports/implementation/T-018.md`, `T-018A.md`, `T-018B.md`
- **Reviews:** `reports/reviews/RV-047.md` (FAIL), `RV-048.md` (T-018A FAIL), `RV-049.md` (final
  re-review PASS)
- **Verification:** RV-049 PASS and Manager final gate on 2026-12-14: prompt modules 28 passed; full AI
  suite 344 passed + 1 skipped; Ruff/mypy exit 0 (59 files); `STRUCTURE OK`. Independent probe:
  `get(id)` → 1.1.0; `get(id,"1.0.0")` → released entry with hash
  `5b700e02…a96`; lock OK with both hashes; `assemble(version="1.0.0")` raises the typed guard error
  containing only id and version; default assembly uses 1.1.0 with schema before data and untrusted
  content only in the user message.
- **Objective:** Centralize versioned prompts and assemble untrusted content safely.
- **Requirements:** NFR-SEC-009, NFR-DEV-005, D-024
- **Scope:** Prompt registry with IDs/versions/hashes; system/developer/user roles; delimiters; data-
  not-instructions rules; schema insertion; token budget hooks; snapshot tests; injection corpus.
- **Allowed paths:** `services/ai/src/prompts/**`, `services/ai/tests/**`
- **Out of scope:** Tool-specific prompt content beyond a base template; model calls.
- **Acceptance criteria:** Untrusted text cannot be interpolated into system instructions; versions
  are recorded in results/metrics; injection corpus does not change tool behavior; no secrets in
  prompts; token estimates are available.
- **Required tests:** Injection corpus; delimiter escape attempts; version hash; snapshot; token
  budget; no cross-job content.
- **Privacy/security:** Core prompt-injection control; no real data.
- **Performance:** Token estimate overhead only.
- **Deliverables:** Registry, assembly helpers, tests,
  `reports/implementation/T-018.md`.

#### T-018A — Multi-version registry, byte-identical instructions, and block confinement

- **Status:** `VERIFIED` (completed via T-018B; T-018 final re-review RV-049 PASS)
- **Prompt:** `prompts/fix-T-018-01.md`
- **Implementation:** `reports/implementation/T-018A.md`
- **Reviews:** `reports/reviews/RV-048.md` (FAIL; RV47 findings fixed, archived v1.0.0 rewritten under
  the same version), `RV-049.md` (final re-review PASS)
- **Dependencies:** T-013D, T-014, T-016 (`VERIFIED`); T-018 implementation present
- **Objective:** Make versioned lookup real, keep system/developer messages byte-identical to the
  registry by moving the schema block to the user message, and prove per-field content confinement.
- **Requirements:** NFR-SEC-009, NFR-DEV-005, D-024
- **Scope:** Version-aware index/registry with semver ordering and per-entry lock records; template
  bump to 1.1.0 without `{{SCHEMA_BLOCK}}`; schema block in the user message; confinement invariant;
  neutralized-value corpus comparison; lock regeneration; tests.
- **Allowed paths:** `services/ai/src/prompts/**`, `services/ai/tests/**`,
  `reports/implementation/T-018A.md`
- **Out of scope:** Model calls, datasets, API/config, Compose, T-026/T-030 adoption, planning docs.
- **Acceptance criteria:** Two versions coexist with correct latest/exact resolution; numeric semver
  ordering; duplicate `(id, version)` rejected; lock pins every entry; instruction messages exactly
  equal to registry values; schema block single and inert in the user message; confinement proven and
  negative-tested; corpus rates remain 1.0 with `n`; suites and structure verifier pass.
- **Required tests:** Multi-version lookup, semver ordering, duplicate rejection, lock mismatch,
  byte-equality, schema placement, confinement pass/fail, neutralized corpus comparison, budget and
  neutralization regressions.
- **Privacy/security:** Synthetic data only; no content logging; counts/booleans in results.
- **Performance:** Token estimation only; no claim.
- **Deliverables:** Corrected prompts package and tests, `reports/implementation/T-018A.md`.

#### T-018B — Immutable released prompt version and renderability guard

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-018-02.md`
- **Implementation:** `reports/implementation/T-018B.md`
- **Review:** `reports/reviews/RV-049.md` (final re-review PASS; covered T-018/T-018A/T-018B)
- **Dependencies:** T-018A implementation present; T-013D, T-014, T-016 (`VERIFIED`)
- **Objective:** Restore the released v1.0.0 prompt byte-for-byte, pin its historical hash, and reject
  non-renderable versions explicitly so prompt history cannot be rewritten.
- **Requirements:** NFR-DEV-005, NFR-SEC-009, D-024
- **Scope:** `base_v1.py` restored from the released commit; lock regenerated to the released v1.0.0
  hash; historical string/hash pin test; `PromptVersionNotRenderableError` guard in `assemble()`; tests.
- **Allowed paths:** `services/ai/src/prompts/**`, `services/ai/tests/**`,
  `reports/implementation/T-018B.md`
- **Out of scope:** v1.1.0 content, assembly contract, datasets, API/config, Compose, T-026/T-030.
- **Acceptance criteria:** v1.0.0 byte-identical to release with hash `5b700e02…a96`; v1.1.0 hash
  unchanged; historical pin test; `get(id,"1.0.0")` succeeds; `assemble(version="1.0.0")` raises the
  typed guard error; default assembly uses 1.1.0; suites and structure verifier pass.
- **Required tests:** Released-string equality, historical hash constant, lock match/mismatch, lookup
  semantics, guard rejection, default assembly, corpus rates, full regression.
- **Privacy/security:** Synthetic data only; value-free errors; no content logging.
- **Performance:** Token estimation only; no claim.
- **Deliverables:** Restored version module, guard, tests, `reports/implementation/T-018B.md`.

#### T-019 — Evidence model and claim ledger contract

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-019.md`
- **Implementation:** `reports/implementation/T-019.md`
- **Reviews:** `reports/reviews/RV-025.md` (FAIL), `RV-026` (T-019A PASS), `RV-027.md` (final re-review PASS)
- **Verification:** RV-027 PASS and Manager final gate on 2026-12-14: AI container 155 passed + 1
  skipped, Ruff/mypy exit 0, drift check exit 0, contracts tests exit 0, `STRUCTURE OK`.
- **Objective:** Implement the structured evidence and claim model used by all tools.
- **Requirements:** FR-EVID-001–005, FR-GEN-003, D-006
- **Dependencies:** T-007, T-013, T-013A
- **Scope:** Pydantic/Zod evidence and claim schemas; stable IDs; source locators; claim status;
  deterministic quote-support validator; dedupe; fixtures; version.
- **Allowed paths:** `services/ai/src/schemas/**`, `services/ai/src/validators/**`,
  `packages/contracts/**`, `services/ai/tests/**`
- **Out of scope:** Tool workflows, retrieval (T-032), UI ledger rendering (T-039).
- **Acceptance criteria:** Evidence IDs are stable for identical source/locator; fabricated quotes
  fail; unknown/user-confirmed states are distinct; unsupported claims are detectable; unknown fields
  rejected.
- **Required tests:** Quote support; normalization; fabricated quote; duplicate evidence; unknown/
  user-confirmed; contract round-trip.
- **Privacy/security:** Evidence text is job data; never logged; no cross-job IDs.
- **Performance:** Linear scan per evidence set; bounded by input limits.
- **Deliverables:** Evidence/claim contract, validator, tests,
  `reports/implementation/T-019.md`.

#### T-019A — Evidence contract documentation, dedupe, and ID integrity

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-019-01.md`
- **Implementation:** `reports/implementation/T-019A.md`
- **Review:** `reports/reviews/RV-026.md` (PASS)
- **Verification:** RV-026 PASS and Manager final gate on 2026-12-14: AI container 155 passed + 1
  skipped, Ruff/mypy exit 0, drift check exit 0, contracts tests exit 0, `STRUCTURE OK`.
- **Objective:** Document the evidence/claim contract, compare canonical payloads in dedupe, and verify evidence ID derivation and uniqueness.
- **Requirements:** FR-EVID-001–005, D-006
- **Dependencies:** T-019, RV-025
- **Scope:** Contracts README section, dedupe conflict rule, ledger ID verification/uniqueness, tests, report.
- **Allowed paths:** `packages/contracts/README.md`, `services/ai/src/validators/evidence.py`, `services/ai/src/validators/claims.py`, `services/ai/src/schemas/evidence.py` (if needed), `services/ai/tests/**`, `reports/implementation/T-019A.md`
- **Out of scope:** Planning documents, old reports, tool workflows, retrieval, UI.
- **Acceptance criteria:** README section present; normalized duplicates merge; true collisions raise; mismatched and duplicate evidence IDs fail; all suites and drift check pass.
- **Required tests:** Whitespace-variant merge, forced collision, ID mismatch, duplicate IDs, existing suites, drift check, structure verifier.
- **Privacy/security:** ID/count-only results; no text logging; synthetic fixtures.
- **Performance:** N/A.
- **Deliverables:** Updated contract docs/validators/tests, `reports/implementation/T-019A.md`.

---

### Phase 2 — Intake and job runtime

#### T-020 — Client-side PDF text extraction and normalization

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-020.md`
- **Implementation:** `reports/implementation/T-020.md`
- **Review:** `reports/reviews/RV-011.md` (PASS)
- **Verification:** RV-011 PASS and Manager final gate on 2026-12-13: Vitest 48 passed, lint/
  typecheck/build exit 0, Playwright 13 passed (12.4 s), `pnpm run verify:structure` → `STRUCTURE OK`
  (exit 0). RV11-SUG-001/002 are non-blocking follow-ups. Node 22 toolchain remains NOT VERIFIED.
- **Objective:** Extract text from text-based PDFs in the browser, normalize it, and send only text
  plus locators.
- **Requirements:** FR-INGEST-001–003, NFR-COMP-002, D-007
- **Dependencies:** T-002
- **Scope:** PDF.js worker; page/line reconstruction; limits (size/pages/chars); encrypted/scanned/
  empty detection; control-character cleanup; locator model; tests with synthetic PDFs.
- **Allowed paths:** `apps/web/src/features/intake/**`, `apps/web/src/app/(tools)/intake/**`,
  `apps/web/e2e/**`, `apps/web/**` tests, `packages/ui/**`, `apps/web/package.json`, `pnpm-lock.yaml`
- **Manager authorization (2026-12-13):** `pdfjs-dist` may be added as an exact-pinned direct web
  dependency with the lockfile update. A minimal `/intake` page is allowed so that browser-level
  extraction and no-upload checks can run; T-029 extends it into the shared tool input.
- **Out of scope:** Server upload, OCR, PDF generation (T-038), tool forms.
- **Acceptance criteria:** Text PDF extracts correctly with page/line locators; scanned/encrypted/
  oversized files are rejected with actionable messages; no PDF binary is uploaded; XSS text is
  treated as text; limits enforced.
- **Required tests:** Synthetic text PDF; multi-page; scanned; encrypted; oversized; empty; control
  characters; network inspection (no binary).
- **Privacy/security:** Local extraction; no upload; no third-party service.
- **Performance:** Measure extraction time per page; do not claim a target before measurement.
- **Deliverables:** Extraction module, tests, fixtures,
  `reports/implementation/T-020.md`.

#### T-021 — Resume schema v1 and validators

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-021.md`
- **Implementation:** `reports/implementation/T-021.md`
- **Review:** `reports/reviews/RV-028.md` (PASS)
- **Verification:** RV-028 PASS and Manager final gate on 2026-12-14: AI container 176 passed + 1
  skipped, Ruff/mypy exit 0, drift check exit 0, contracts tests exit 0, `STRUCTURE OK`.
  RV28-SUG-001/002/003 are non-blocking follow-ups.
- **Objective:** Define the structured resume profile with evidence references and deterministic
  validators.
- **Requirements:** FR-RESUME-001–005, FR-GEN-004
- **Dependencies:** T-007, T-019
- **Scope:** Contact, summary, experience, education, skills, projects, certifications; evidence IDs;
  null/unknown handling; date preservation; exact-field checks; contracts; fixtures.
- **Allowed paths:** `services/ai/src/schemas/**`, `services/ai/src/validators/**`,
  `packages/contracts/**`, `services/ai/tests/**`
- **Out of scope:** Extraction prompt/workflow (T-030), UI.
- **Acceptance criteria:** Schema rejects unknown fields; missing values remain null/absent; dates/
  employers/titles preserve source; every item can reference evidence; validators detect invented
  dates/metrics.
- **Required tests:** Valid/invalid fixtures; nulls; exact dates; fabricated metric; evidence
  coverage; contract round-trip.
- **Privacy/security:** Resume content is job-scoped; no logging.
- **Performance:** Validation is linear.
- **Deliverables:** Resume schema, validators, tests,
  `reports/implementation/T-021.md`.

#### T-022 — JD schema v1 and requirement normalizer

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-022.md`
- **Reviews:** `reports/reviews/RV-029.md` (FAIL), `RV-030.md` (re-review PASS)
- **Implementation:** `reports/implementation/T-022.md`
- **Verification:** RV-030 PASS and Manager final gate on 2026-12-14: AI container 199 passed + 1
  skipped, Ruff/mypy exit 0, drift check exit 0, contracts tests exit 0, `STRUCTURE OK`.
  RV30-SUG-001/002/003 are non-blocking follow-ups.
- **Objective:** Define the structured job description and a deterministic skill/requirement
  normalizer.
- **Requirements:** FR-JD-001–004
- **Dependencies:** T-007, T-019
- **Scope:** Role/company; mandatory/optional/responsibilities/qualifications; source quotes; alias
  map; normalization; ambiguity flags; contracts; fixtures.
- **Allowed paths:** `services/ai/src/schemas/**`, `services/ai/src/validators/**`,
  `services/ai/src/retrieval/**` (alias data only), `packages/contracts/**`, `services/ai/tests/**`
- **Out of scope:** JD workflow (T-031), retrieval (T-032).
- **Acceptance criteria:** Mandatory vs optional is represented; quotes preserved; alias mapping is
  versioned and deterministic; no requirement invented; unknown fields rejected.
- **Required tests:** Alias map; must/optional fixtures; quote preservation; contradictory JD;
  invented requirement negative; contract.
- **Privacy/security:** JD text job-scoped; no logging.
- **Performance:** Normalization is linear.
- **Deliverables:** JD schema, alias map, validators, tests,
  `reports/implementation/T-022.md`.

#### T-022A — Complete JD deliverable and correct alias matching

- **Status:** `VERIFIED`
- **Prompt:** `prompts/fix-T-022-01.md`
- **Review:** `reports/reviews/RV-030.md` (PASS; the fix and the T-022 re-review were combined)
- **Objective:** Complete the T-022 deliverable (tests, fixtures, export, README, report, timing) and fix the normalizer defects found in RV-029.
- **Requirements:** FR-JD-001–004, D-006
- **Dependencies:** T-022 (partial), RV-029
- **Scope:** Alias normalization/matching, JD tests and fixtures, contract export and regeneration, README section, normalization observation, report.
- **Allowed paths:** `services/ai/src/schemas/**`, `services/ai/src/validators/**`, `services/ai/src/retrieval/**` (alias data only), `packages/contracts/**`, `services/ai/tests/**`, `reports/implementation/T-022.md`
- **Out of scope:** JD workflow (T-031), retrieval engine (T-032), planning documents, new dependencies.
- **Acceptance criteria:** Reviewer probes pass; all original T-022 ACs met; tests exercise every module; `JobDescription` exported and drift-checked; report complete.
- **Required tests:** Alias probes, must/optional, quotes, contradictions, invented skills, duplicates, ambiguity, unknown fields, sentinel, contract round-trip.
- **Privacy/security:** No JD text logging; ID/path-only results; synthetic fixtures.
- **Performance:** Record normalization timing for a 50 KB synthetic JD.
- **Deliverables:** Completed JD contract/normalizer, tests, regenerated contracts, `reports/implementation/T-022.md`.

#### T-023 - PII minimization and redaction preprocessor

- **Status:** `VERIFIED`
- **Prompt:** `prompts/task-023.md`
- **Implementation:** `reports/implementation/T-023.md`
- **Review:** `reports/reviews/RV-031.md` (PASS)
- **Verification:** RV-031 PASS and Manager final gate on 2026-12-14: AI container 210 passed + 1
  skipped, Ruff/mypy exit 0, `STRUCTURE OK`. RV31-SUG-001/002 are non-blocking follow-ups; the
  redactor is not yet wired into prompt assembly.
- **Objective:** Reduce direct identifiers before inference while preserving professional facts.
- **Requirements:** NFR-PRIV-003, NFR-PRIV-011
- **Dependencies:** T-019, T-021, T-022
- **Scope:** Deterministic email/phone/address/link redaction; configurable policy; preserve
  employer/title/dates/skills; placeholder tokens; false-positive handling; tests; metrics.
- **Allowed paths:** `services/ai/src/security/**`, `services/ai/tests/**`
- **Out of scope:** Full anonymization claims, ML-based NER, reversible mapping, OCR.
- **Acceptance criteria:** Direct identifiers removed where policy requires; professional content
  preserved; redaction is deterministic; no PII in logs; false positives documented; no claim of
  anonymization.
- **Required tests:** Email/phone/address/link fixtures; false positives; university/company names;
  metrics; log sentinel.
- **Privacy/security:** Core minimization control; synthetic fixtures only.
- **Performance:** Linear scan; measure on max input.
- **Deliverables:** Redaction module, policy, tests,
  `reports/implementation/T-023.md`.

#### T-024 — Async job API, Redis Streams queue, and worker skeleton

- **Status:** `VERIFIED` (2026-12-17; RV-074/RV-075 and Manager integrated gate)
- **Prompt:** `prompts/task-024.md`
- **Evidence:** `reports/implementation/T-024.md`, `reports/reviews/RV-074.md`, Manager decision in `REVIEW.md`.
- **Objective:** Implement the universal job lifecycle: submit, queue, claim, execute a stub, report
  status, cancel, purge, and clean up.
- **Requirements:** FR-JOB-001–010, NFR-SEC-007, NFR-REL-001–004, D-003, D-004
- **Dependencies:** T-008, T-009, T-010, T-011, T-024A, T-024B, T-024C
- **Scope:** FastAPI `/internal/v1/jobs`; job hashes/results; stream + consumer group; worker loop;
  state machine; idempotency; cancellation; worker crash reclaim; queue cap; session purge; tests.
- **Carried requirement (RV41-SUG-001):** the real purge must run whenever the cookie signature is
  valid, even if the `sess:{sid}` record is already absent, so AI-side job data bound to a session is
  never orphaned by a delete during the idle-expiry window. Add a test for delete-after-idle-expiry.
- **Carried requirements (RV42-SUG-001/002):** uppercase the HTTP method (or reject a non-uppercase
  value) in the web signer so a caller cannot produce an unverifiable signature; protect the exact
  `/internal/v1` path in addition to `/internal/v1/` so a future route mounted at the prefix root is
  never unauthenticated. Add tests for both before mounting the first internal route.
- **Carried requirements (D-040 / RV46-SUG-001):** attach `worker` to `host-inference` in the Mode B
  override and give `scripts/dev.ps1` a cleanup path that includes the override file (or a `native-down`
  action) so `applysmart-host-inference` never lingers after `down`; verify with a post-down network
  check.
- **Carried requirements (RV50-SUG-001/002/003/004):** emit exactly one `http.request` event for every
  request including 5xx (log in `finally` or the exception handler); classify the fixed `route` label
  from known path prefixes without logging the path; extend the status→error-code map to the documented
  taxonomy (400/405/422 must not become `E_INTERNAL`); and assert request-ID correlation using the real
  web logger rather than rebuilding the web event with the AI logger.
- **Carried requirement (D-042/D-046):** stage T-010's daily quota rules without charging; T-024
  alone charges them atomically with a new job admission after active and queue capacity checks.
  Rejections are fail-closed and do not charge. Test typed `E_RATE_LIMITED`/429 and a safe retry
  hint. No raw IPs, forwarding headers or IP bucket IDs cross the internal API.
- **Carried requirement (RV66-SUG-001):** when implementing the active-job cap, provide a bounded
  retry hint based on the job lifecycle/lease, rather than UTC day expiry; exercise the limit and
  slot release in deterministic tests.
- **Allowed paths:** AI job lifecycle, auth/observability/config seams, contracts, tests, worker
  topology, and narrow web signer/staging/purge wiring as scoped in the T-024 handoff under D-046.
- **Out of scope:** Real AI workflows, LangGraph, UI, inference calls.
- **Acceptance criteria:** Submit returns queued; worker executes a deterministic stub; status
  transitions valid; cancel works queued/running; crash reclaim fails after bounded deliveries; TTL/
  purge delete all data; idempotency returns the same job; no public port; no persistence.
- **Required tests:** State machine; submit/poll/cancel/purge; duplicate; worker crash; queue cap;
  cross-session binding; TTL; no-persistence restart; log sentinel.
- **Privacy/security:** Raw input deleted at terminal; binding enforced; Redis auth/private.
- **Performance:** Default concurrency 1; record queue wait/throughput; no unmeasured claim.
- **Deliverables:** Job API, worker, tests, Compose worker service,
  `reports/implementation/T-024.md`.

#### T-024A — Internal job contracts and configuration

- **Status:** `VERIFIED` (RV-069 PASS and Manager gate, 2026-12-16)
- **Dependencies:** T-004, T-007, T-008, T-009, T-010, T-011 (`VERIFIED`)
- **Prompt:** `prompts/task-024A.md`
- **Scope/gate:** Versioned private envelopes, generated schemas, bounded job settings and
  deterministic contract/config tests. No route, Redis execution, worker or deployment.
- **Evidence:** `reports/implementation/T-024A.md`, prior `reports/reviews/RV-068.md` (FAIL),
  `reports/reviews/RV-069.md` (PASS), and the Manager decision in `REVIEW.md`.

#### T-024A1 — Reproducible AI test image and job contract alignment

- **Status:** `VERIFIED` (RV-069 PASS and Manager gate, 2026-12-16)
- **Dependencies:** T-004, T-007, T-008, T-009, T-010, T-011 (`VERIFIED`); current T-024A
  implementation and RV-068 are the fix baseline, not verified dependencies.
- **Prompt:** `prompts/fix-T-024A-01.md`
- **Scope/gate:** Correct the test-stage fixture packaging and align the new private job contracts
  with the existing Resume Analyzer identifier and terminal envelope. Build and test from the
  current source, regenerate and check contracts, and obtain independent re-review for both tasks.
- **Out of scope:** Runtime Docker stage, deployment, public API, Redis, routes and worker.

#### T-024B — Atomic admission and server-only staging

- **Status:** `VERIFIED` (2026-12-17; RV-071 PASS and Manager gate after T-024B1)
- **Prompt:** `prompts/task-024B.md`
- **Evidence:** `reports/implementation/T-024B.md`, `reports/reviews/RV-070.md`, `reports/reviews/RV-071.md`, and the Manager
  gate entry in `REVIEW.md`.
- **Dependencies:** T-024A, T-010, T-011A
- **Scope/gate:** D-046 staging, exact-idempotency and Redis admission with counter/queue atomicity;
  component and isolated real-Redis integration evidence. Define and test the storage interface
  needed by T-024C. No mounted routes, deployed worker or public job procedures.

#### T-024B1 — Admission privacy, atomicity and lifecycle boundary

- **Status:** `VERIFIED` (2026-12-17; RV-071 PASS and Manager gate)
- **Dependencies:** T-024A, T-010, T-011A (`VERIFIED`); uses the existing T-024B work as the fix baseline.
- **Prompt:** `prompts/fix-T-024B-01.md`
- **Scope/gate:** Correct the privacy boundary, transaction preflight, request identity, expiry
  and bounded purge in the existing staging/admission slice. Correct memory-store parity and
  prove the fixes on isolated Redis. No route, worker, public procedure or deployment.

#### T-024C — Streams worker lifecycle and cleanup

- **Status:** `VERIFIED` (2026-12-17; RV-073 PASS and Manager final gate after T-024C1)
- **Prompt:** `prompts/task-024C.md`
- **Evidence:** `reports/implementation/T-024C.md`, `reports/reviews/RV-072.md`,
  `reports/reviews/RV-073.md`, and the Manager gate in `REVIEW.md`.
- **Dependencies:** T-024B, T-011A
- **Scope/gate:** Deterministic worker, claims and bounded reclaim, terminal transitions, cancellation,
  slot release and purge/expiry races through the verified storage interface. Require isolated
  real-Redis Streams evidence; no running owner-stack worker or public job procedures.
- **Carried requirement (RV70-SUG-002):** implement and verify bounded stream retention and removal
  of eligible entries after acknowledgement, terminal transitions and purge. Preserve pending
  and live jobs and reclaim behavior. No unbounded stream may reach the integrated deployment.

#### T-024C1 — Bounded stream cleanup and reclaim progress

- **Status:** `VERIFIED` (2026-12-17; RV-073 PASS and Manager final gate)
- **Dependencies:** T-024B, T-011A (`VERIFIED`); uses T-024C as the fix baseline.
- **Prompt:** `prompts/fix-T-024C-01.md`
- **Scope/gate:** Preserve bounded work while ensuring cleanup and reclaim scans make progress
  across calls. Verify on isolated Redis without dropping live entries or changing retention.

#### T-024D — Rate-limiter connection lifecycle and Chromium gate

- **Status:** `VERIFIED` (2026-12-17; RV-075 and Manager integrated gate)
- **Dependencies:** T-010/T-010A and T-024A/B/C (`VERIFIED`); T-024 is the fix baseline.
- **Prompt:** `prompts/fix-T-024-01.md`
- **Scope/gate:** Bound Redis client lifetime, stabilize the vault live-region test locator,
  and re-run the full integrated T-024 verification, local deployment and runtime smoke.

#### T-025 — Job polling, cancellation, and error taxonomy in the web app

- **Status:** `VERIFIED` (2026-12-17; RV-077/RV-078 and Manager final gate)
- **Prompt:** `prompts/task-025.md`
- **Evidence:** `reports/implementation/T-025.md`, `reports/reviews/RV-076.md` and Manager decision in `REVIEW.md`.
- **Objective:** Expose job status/result/cancel through tRPC and map internal errors to safe user
  messages.
- **Requirements:** FR-JOB-002–006, FR-JOB-010
- **Dependencies:** T-024
- **Scope:** tRPC `job.create/status/result/cancel`; AI client; ownership checks; polling hook;
  error map; retry-after; tests.
- **Carried requirements (from RV-041):** `RV41-SUG-002` — map a `SessionStoreUnavailableError` (and
  analogous storage outages) to a typed, stable user-safe code with a retry hint instead of a generic
  `INTERNAL_SERVER_ERROR`; `RV41-SUG-003` — enforce the origin/CSRF check in a shared mutation
  middleware so a new cookie-bearing mutation cannot forget it. Add tests for both.
- **Carried requirement (D-042/D-046):** `job.create` must use T-010's request-window guard and the
  T-024 staging/submission flow. Map the control plane's rejection to HTTP 429 / tRPC
  `TOO_MANY_REQUESTS` with safe `retryAfterSeconds`/`Retry-After`; fail closed on limiter outage and
  never expose bucket IDs or handles. Do not charge daily quotas separately. Test combined limits,
  concurrent submits, active-slot release on terminal states, and client retry-after handling.
- **Allowed paths:** `apps/web/src/server/jobs/**`, `apps/web/src/features/jobs/**`, the scoped
  public tRPC and existing signed-client wiring and tests in `prompts/task-025.md`, and the
  implementation report. No contract changes.
- **Out of scope:** Tool-specific inputs/results, visual design beyond shell hooks.
- **Acceptance criteria:** Foreign/expired jobs return not-found; status mapping is exhaustive; cancel
  race returns terminal state; errors contain no internals; retry-after is respected.
- **Required tests:** Ownership; status/result mapping; cancel race; expired; internal error
  sanitization; polling backoff.
- **Privacy/security:** No payload logs; no raw session binding in browser.
- **Performance:** Poll 1s→3s backoff; measure request volume.
- **Deliverables:** tRPC job procedures, client/hook, tests,
  `reports/implementation/T-025.md`.

#### T-025A — Cold-start Chromium readiness regression

- **Status:** `VERIFIED` (2026-12-17; RV-077/RV-078 and Manager final gate)
- **Dependencies:** T-024/T-024D (`VERIFIED`); T-025 provides the fix baseline.
- **Prompt:** `prompts/fix-T-025-01.md`
- **Completed review prompt:** `prompts/review-T-025A.md`
- **Scope/gate:** Repair the cold-start home-health test gate without weakening assertions;
  repeat the full Chromium sequence and independently verify the signed job workflow.
  No production code or redeployment.

#### T-026 — LangGraph runtime wrapper and execution bounds

- **Status:** `TODO` (T-024 verified; scope the wrapper limit/evaluation gate before activation)
- **Objective:** Provide one wrapper that enforces graph limits, cancellation, deadlines, and in-memory
  checkpointing.
- **Requirements:** FR-JOB-010, NFR-SEC-009, NFR-PERF-002, D-005, D-024
- **Dependencies:** T-016, T-018, T-024
- **Scope:** Graph runner; recursion/LLM-call/tool-call limits; node timeout; deadline; cancel check;
  memory checkpointer; node/phase logging; tool allowlist; tests.
- **Allowed paths:** `services/ai/src/graphs/**`, `services/ai/src/workers/**`,
  `services/ai/tests/**`
- **Out of scope:** Concrete tool graphs (T-033+), durable checkpoints, external tools.
- **Acceptance criteria:** Recursion limit stops; LLM/tool call caps stop; timeout/cancel produce
  typed errors; no checkpoint persistence; state is never logged; unregistered tools cannot run.
- **Required tests:** Recursion; call cap; timeout; cancel; no Redis/disk checkpoint; tool denial;
  log sentinel.
- **Privacy/security:** State is ephemeral; no cross-job sharing; no network.
- **Performance:** Bounded; record overhead.
- **Deliverables:** Runtime wrapper, tests,
  `reports/implementation/T-026.md`.

#### T-027 — Cleanup lifecycle integration tests

- **Status:** `READY` (2026-12-17; dependencies verified, deterministic and real-Redis gates scoped)
- **Prompt:** `prompts/task-027.md`
- **Objective:** Prove cleanup for success, failure, cancellation, expiry, session deletion, and worker
  crash across the full job lifecycle.
- **Requirements:** FR-JOB-007, NFR-PRIV-005–007
- **Dependencies:** T-011, T-024, T-025
- **Scope:** Lifecycle test matrix; Redis key/TTL inspection; purge; crash simulation; cleanup-lag
  metric; partial-deletion behavior; tests.
- **Allowed paths:** `services/ai/tests/**`, `apps/web/**` tests, `services/ai/src/storage/**`,
  `services/ai/src/workers/**`
- **Out of scope:** Real model workflows.
- **Acceptance criteria:** No job/input/result/idempotency key survives the retention window; raw
  input is gone at terminal; session purge removes all binding keys; partial failure is reported;
  sweeper is idempotent.
- **Required tests:** Full matrix; fake clock; restart; purge failure; orphan keys; no persistence.
- **Privacy/security:** Primary deletion evidence.
- **Performance:** Cleanup completes within configured interval; measure lag.
- **Deliverables:** Lifecycle tests, cleanup metrics,
  `reports/implementation/T-027.md`.

#### T-028 — Job UI shell: progress, cancellation, errors, session deletion

- **Status:** `BLOCKED` (2026-12-17; partial-purge retry design required)
- **Objective:** Build the accessible shared shell for all tool pages, including progress, cancel,
  error/retry, and session deletion.
- **Requirements:** FR-JOB-003/004/006, FR-SES-004, NFR-A11Y-001–003
- **Dependencies:** T-002, T-025
- **Blocking gap (MG-078-001):** `session.delete` clears the cookie even when purge returns
  `partial`; a subsequent cookie-less request cannot retry the original purge. Resolve the
  retry design in writing against ARCHITECTURE §5.4 and PRIVACY §7.1 before building the control.
- **Scope:** Tool layout; input/result regions; progress with announcements; cancel; error/retry;
  delete-session control with confirmation; expiry notice; tests.
- **Allowed paths:** `apps/web/src/app/(tools)/**`, `apps/web/src/features/jobs/**`,
  `packages/ui/**`, `apps/web/**` tests
- **Out of scope:** Tool-specific forms/results, vault UI.
- **Acceptance criteria:** Keyboard operable; status announced; cancel works; errors safe; session
  deletion works and reports partial; no raw input in localStorage/sessionStorage.
- **Required tests:** Playwright keyboard/screen-reader semantics; polling; cancel; error; delete;
  expiry.
- **Privacy/security:** No raw text storage; no telemetry.
- **Performance:** No unmeasured target.
- **Deliverables:** Shared shell, tests,
  `reports/implementation/T-028.md`.

#### T-029 — Tool input page and client request adapter

- **Status:** `TODO`
- **Objective:** Provide the shared input experience (paste/PDF), client validation, and job
  submission adapter for tools.
- **Requirements:** FR-INGEST-001/002/004, FR-JOB-001
- **Dependencies:** T-020, T-025, T-028
- **Scope:** Textarea; PDF drop/extract; limits; char count; validation messages; job create adapter;
  loading/error states; tests.
- **Allowed paths:** `apps/web/src/features/intake/**`, `apps/web/src/app/(tools)/**`,
  `packages/ui/**`, `apps/web/**` tests
- **Out of scope:** Tool-specific result rendering, vault, AI workflows.
- **Acceptance criteria:** Paste and PDF work; limits enforced client-side and server-side; scanned
  PDF message; no binary upload; injection text is displayed as text; session expiry handled.
- **Required tests:** Paste; PDF; oversized; scanned; empty; XSS text; session missing; network.
- **Privacy/security:** Local extraction; no binary upload; no localStorage.
- **Performance:** Measure extraction/submit; no claim.
- **Deliverables:** Input components, adapter, tests,
  `reports/implementation/T-029.md`.

---

### Phase 3 — Core tools

#### T-030 — Resume Analyzer workflow

- **Status:** `TODO`
- **Objective:** Extract a structured, evidence-backed resume profile from normalized text.
- **Requirements:** FR-RESUME-001–005, FR-EVID-002/003
- **Dependencies:** T-013A, T-013C, T-021, T-023, T-026, T-029
- **Owner direction (D-043/D-044, 2026-12-16):** this task is the core of the first real-model vertical
  slice (D-045); real-model evaluation uses the local hardware/native Ollama (D-043) with synthetic/
  sanitized/versioned data, establishes a real-model baseline before final numeric threshold approval
  is requested (owning task/Manager), and never substitutes mock-only evidence for the required
  real-model run. Proposed EVALS thresholds remain unapproved until the baseline exists and OQ-028 is
  approved; do not weaken checks.
- **Scope:** Single structured extraction (no LangGraph); prompt; schema; evidence; validators;
  ambiguity/missing flags; mock fixtures; eval; result contract.
- **Allowed paths:** `services/ai/src/graphs/resume_analyzer/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/src/schemas/**`, `services/ai/evals/**`,
  `services/ai/tests/**`
- **Out of scope:** UI (T-039), Gap Finder, Resume Creator.
- **Acceptance criteria:** Profile matches schema; dates/employers/titles preserved; evidence coverage;
  no invention; invalid output fails safely; token budget enforced; result includes warnings.
- **Required tests:** Gold fixtures; exact fields; missing dates; injection; malformed output; token
  budget; evidence; mock e2e.
- **Privacy/security:** Redaction before prompt; no payload logs; job-scoped.
- **Performance:** Enforce 2–4K token budget hypothesis; record latency/tokens; no accuracy claim.
- **Deliverables:** Workflow, prompts, tests, eval results,
  `reports/implementation/T-030.md`.

#### T-031 — JD Analyzer workflow

- **Status:** `TODO`
- **Objective:** Extract mandatory/optional requirements, responsibilities, and qualifications with
  source quotes.
- **Requirements:** FR-JD-001–004
- **Dependencies:** T-013A, T-013C, T-022, T-023, T-026, T-029
- **Scope:** Structured extraction; quotes; deterministic normalization; ambiguity flags; mock
  fixtures; eval; result contract.
- **Allowed paths:** `services/ai/src/graphs/jd_analyzer/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/src/schemas/**`, `services/ai/evals/**`,
  `services/ai/tests/**`
- **Out of scope:** UI, Gap Finder, retrieval.
- **Acceptance criteria:** Must/optional separated; quotes preserved; no invented requirements;
  normalization deterministic; budget enforced; warnings for contradictions.
- **Required tests:** Gold fixtures; quotes; must/optional; contradictory JD; injection; malformed;
  budget; mock e2e.
- **Privacy/security:** JD job-scoped; no logs.
- **Performance:** Enforce 1.5–3K token hypothesis; record metrics.
- **Deliverables:** Workflow, prompts, tests, eval results,
  `reports/implementation/T-031.md`.

#### T-032 — Evidence retrieval (structured + lexical)

- **Status:** `TODO` (D-008 approved as modified; depends on T-019, T-030, T-031)
- **Objective:** Retrieve the most relevant evidence for a requirement/question using deterministic
  selection and BM25, without embeddings.
- **Requirements:** FR-GAP-002, FR-QST-002, NFR-COST-003, D-008
- **Dependencies:** T-013A, T-019, T-030, T-031
- **Scope:** In-memory index; exact/alias matching; BM25; section-aware ranking; top-k; citations;
  no persistence; tests; ablation hook.
- **Allowed paths:** `services/ai/src/retrieval/**`, `services/ai/tests/**`,
  `services/ai/evals/**`
- **Out of scope:** Embeddings/vector DB, cross-session indexes, production UI.
- **Acceptance criteria:** Deterministic ranking; empty results handled; no cross-job data; citations
  correct; top-k bounded; no persistence.
- **Required tests:** Exact/alias/BM25; empty; ties; cross-job isolation; no-persistence; citation.
- **Privacy/security:** Job-scoped memory only.
- **Performance:** Measure retrieval latency; bounded corpus.
- **Deliverables:** Retrieval module, tests, ablation baseline,
  `reports/implementation/T-032.md`.

#### T-033 — Gap Finder workflow

- **Status:** `TODO`
- **Objective:** Compare resume evidence with JD requirements and produce cited matches, partials,
  gaps, and unknowns.
- **Requirements:** FR-GAP-001–005
- **Dependencies:** T-013B, T-013C, T-030, T-031, T-032
- **Scope:** Deterministic matching first; conditional LLM for ambiguous pairs; citation validation;
  classification; learning suggestions without negative claims; mock/eval.
- **Allowed paths:** `services/ai/src/graphs/gap_finder/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/src/validators/**`, `services/ai/evals/**`,
  `services/ai/tests/**`
- **Out of scope:** UI, resume generation, scoring as objective truth.
- **Acceptance criteria:** Matched/partial/missing/unknown classifications; every item cites evidence
  + JD quote; no match without evidence; no "lacks skill" claim from missing documentation; bounded
  calls.
- **Required tests:** Gold pairs; missing evidence; ambiguous pairs; injection; citation validator;
  call-count; mock e2e.
- **Privacy/security:** Redaction; no logs.
- **Performance:** Enforce 3–6K token hypothesis; deterministic-first call count.
- **Deliverables:** Workflow, tests, eval results,
  `reports/implementation/T-033.md`.

#### T-034 — JD Questionnaire workflow

- **Status:** `TODO`
- **Objective:** Answer application questions using exact retrieval, verified evidence, and saved
  answers, with explicit unknowns.
- **Requirements:** FR-QST-001–005
- **Dependencies:** T-013B, T-013C, T-019, T-032
- **Scope:** Question parsing; exact retrieval; conditional generation; length/format constraints;
  citation/source display; unknown prompts; mock/eval.
- **Allowed paths:** `services/ai/src/graphs/questionnaire/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/evals/**`, `services/ai/tests/**`
- **Out of scope:** Vault UI, auto-submission, external forms.
- **Acceptance criteria:** Saved answer reuse; citations; no invented personal facts; length limits;
  unknown handling; user edit/approval in UI later.
- **Required tests:** Exact match; unknown; length; injection; conflicting answers; mock e2e.
- **Privacy/security:** Saved answers only if user selects them; no silent vault access.
- **Performance:** Enforce 2–5K token hypothesis; retrieval before generation.
- **Deliverables:** Workflow, tests, eval results,
  `reports/implementation/T-034.md`.

#### T-035 — Resume Creator planner and generator

- **Status:** `TODO`
- **Objective:** Generate a tailored resume through a bounded planner → generator flow using only
  verified evidence.
- **Requirements:** FR-GEN-001–005, FR-GEN-007
- **Dependencies:** T-013B, T-013C, T-030, T-031, T-032, T-026
- **Scope:** Planner selects evidence; generator drafts structured resume; claim ledger; deterministic
  factual-field preservation; mock/eval.
- **Allowed paths:** `services/ai/src/graphs/resume_creator/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/src/schemas/**`, `services/ai/evals/**`,
  `services/ai/tests/**`
- **Out of scope:** Verifier/repair (T-036), PDF (T-038), UI.
- **Acceptance criteria:** No new facts; every bullet has evidence; factual fields verbatim; schema
  valid; budget/call limits; deterministic planner behavior where possible.
- **Required tests:** Gold fixtures; unsupported claim fixtures; exact fields; planner cap; injection;
  malformed; mock e2e.
- **Privacy/security:** Redaction; no payload logs; job-scoped.
- **Performance:** Enforce 6–12K token hypothesis; bounded calls.
- **Deliverables:** Planner/generator, tests, eval results,
  `reports/implementation/T-035.md`.

#### T-036 — Claim verifier and bounded repair loop

- **Status:** `TODO`
- **Objective:** Deterministically verify generated claims against evidence and allow at most one
  repair.
- **Requirements:** FR-EVID-003/004, FR-GEN-003/004/006, FR-COVER-002
- **Dependencies:** T-013A, T-019, T-035
- **Scope:** Claim extraction/normalization; quote support; factual field checks; unsupported removal/
  flagging; one repair call; failure/partial result; tests.
- **Allowed paths:** `services/ai/src/validators/**`, `services/ai/src/graphs/**`,
  `services/ai/src/nodes/**`, `services/ai/evals/**`, `services/ai/tests/**`
- **Out of scope:** New generation features, UI.
- **Acceptance criteria:** Fabricated quotes fail; unsupported claims removed/flagged; factual fields
  match; repair max one; failure is explicit; zero unsupported claims on eval set.
- **Required tests:** Fabricated quote; metric; employer/date mismatch; repair success/failure; cap;
  eval gate.
- **Privacy/security:** No logs of claim text.
- **Performance:** Linear validation; one repair max.
- **Deliverables:** Verifier, tests, eval report,
  `reports/implementation/T-036.md`.

#### T-037 — Cover Letter generator

- **Status:** `TODO`
- **Objective:** Generate an evidence-backed cover letter with length/tone controls.
- **Requirements:** FR-COVER-001–004
- **Dependencies:** T-013B, T-013C, T-032, T-036
- **Scope:** Retrieval; generation; verifier integration; length/tone; text/PDF export contract;
  mock/eval.
- **Allowed paths:** `services/ai/src/graphs/cover_letter/**`, `services/ai/src/nodes/**`,
  `services/ai/src/prompts/**`, `services/ai/evals/**`, `services/ai/tests/**`
- **Out of scope:** UI (T-039), email sending.
- **Acceptance criteria:** No unsupported claims; length/tone constraints; evidence ledger; user
  editable; export.
- **Required tests:** Gold fixtures; unsupported claims; length/tone; injection; mock e2e.
- **Privacy/security:** Job-scoped; no logs.
- **Performance:** Enforce 2–4K token hypothesis.
- **Deliverables:** Workflow, tests, eval results,
  `reports/implementation/T-037.md`.

#### T-038 — Client-side PDF rendering and export

- **Status:** `TODO` (D-007 approved; depends on T-035)
- **Objective:** Render a structured resume to a selectable-text, ATS-friendly PDF in the browser.
- **Requirements:** FR-PDF-001–003, FR-GEN-005, D-007
- **Dependencies:** T-035
- **Scope:** PDF renderer; layout; fonts; reading order; multi-page; download; tests; text extraction
  verification.
- **Allowed paths:** `apps/web/src/features/pdf/**`, `packages/ui/**`, `apps/web/**` tests
- **Out of scope:** Server rendering, OCR, cover-letter PDF if deferred.
- **Acceptance criteria:** Selectable text; logical order; no rasterized text; standard/embedded fonts;
  page breaks; no server call; accessible download.
- **Required tests:** Text extraction from generated PDF; visual snapshot; multi-page; long content;
  ATS smoke; network inspection.
- **Privacy/security:** Local generation; no upload.
- **Performance:** Measure render time; no claim.
- **Deliverables:** Renderer, tests,
  `reports/implementation/T-038.md`.

#### T-039A — First real-model vertical slice: Resume Analyzer result view

- **Status:** `TODO` (created 2026-12-16 by D-045; dependencies T-028, T-029, T-030 not yet verified)
- **Objective:** Render the completed Resume Analyzer result in the shared tool shell for the first
  real-model vertical slice: structured extracted profile, evidence references, warnings/unsupported
  flags, loading/empty/error states, and accessible result display. No other tool UIs.
- **Requirements:** FR-RESUME-004, FR-EVID-002/003, NFR-A11Y-001–003, D-045
- **Dependencies:** T-028, T-029, T-030
- **Scope:** Single-tool result view for Resume Analyzer; evidence/claim display; warnings; copy/edit
  affordances as defined by T-030 result contract; loading/empty/error; accessibility; browser E2E
  against the real local-model flow using synthetic resume PDF/text (no plaintext in browser storage;
  no external network/telemetry). No AI workflow changes.
- **Allowed paths:** `apps/web/src/app/(tools)/**`, `apps/web/src/features/**`, `packages/ui/**`,
  `apps/web/e2e/**`, `apps/web/**` tests
- **Out of scope:** JD/Gap/Questionnaire/Resume Creator/Cover Letter result views and PDF generation
  (remaining T-039), new AI workflows, vault integration (T-044), prompt/threshold tuning.
- **Acceptance criteria:** After a real-model Resume Analyzer job completes via T-029/T-030, the shell
  displays the schema-validated structured profile with evidence review and warnings; unsupported or
  unknown fields are flagged; keyboard/screen-reader accessible; no raw input/result persists in
  browser storage; browser E2E passes; evidence is real, not mock-only, for the real-model slice.
- **Required tests:** Browser E2E (upload/extract → session → submit → progress → result/evidence);
  component tests for states/a11y/warnings; real-model evaluation evidence from T-030 baseline run
  (not browser tests alone); network/storage privacy assertions.
- **Privacy/security:** No localStorage of inputs/results; no third-party scripts; outputs rendered as
  text; no payload logs.
- **Performance:** Record journey timing; no unmeasured target.
- **Deliverables:** First-slice result view and tests, `reports/implementation/T-039A.md`.

#### T-039 — Core tool UI integration and accessibility (remaining tools)

- **Status:** `TODO` (Resume Analyzer result view split into T-039A by D-045)
- **Objective:** Connect the remaining JD/Gap/Questionnaire/Resume Creator/Cover Letter results to the
  shared shell with evidence review and PDF export.
- **Requirements:** FR-RESUME-004, FR-JD-004, FR-GAP-003, FR-QST-005, FR-GEN-007, FR-COVER-004,
  NFR-A11Y-001–003
- **Dependencies:** T-028, T-031, T-033, T-034, T-035, T-037, T-038, T-039A
- **Scope:** Remaining result views; evidence/claim display; warnings; edit/copy; generate PDF;
  loading/empty/error; accessibility; tests. T-039A owns the first-slice Resume Analyzer view.
- **Allowed paths:** `apps/web/src/app/(tools)/**`, `apps/web/src/features/**`, `packages/ui/**`,
  `apps/web/**` tests
- **Out of scope:** Vault (T-044), new AI workflows, duplicating T-039A's Resume Analyzer view.
- **Acceptance criteria:** Every tool journey works end-to-end with mock; evidence visible; unsupported
  claims flagged; keyboard/screen reader; no raw text in browser storage; no telemetry.
- **Required tests:** Playwright journeys per tool; evidence display; warnings; PDF download;
  accessibility; session expiry.
- **Privacy/security:** No localStorage of inputs; no third-party scripts.
- **Performance:** No unmeasured target; record journey timings.
- **Deliverables:** Tool UIs, tests,
  `reports/implementation/T-039.md`.

---

### Phase 4 — Vault

#### T-040 — Vault crypto core and test vectors

- **Status:** `VERIFIED` (Manager gate 2026-12-15 after RV-058 PASS; closed via T-0401/T-0401A)
- **Prompt:** `prompts/task-040.md`; corrections `prompts/fix-T-040-01.md`, `prompts/fix-T-0401-01.md`
- **Dependencies:** T-002, T-006 (both `VERIFIED`)
- **Implementation:** `reports/implementation/T-040.md` (commit `b44f3a9`)
- **Review:** `reports/reviews/RV-056.md` (PASS; 1 suggestion `RV56-SUG-001`, carried into T-0401 as
  required)
- **Manager gate note (2026-12-15):** the review PASS did not survive the post-commit gate. On the
  committed tree at HEAD `b44f3a9`, `scripts/ci/tests.ps1` is **51/54** (three failures: "current tree
  passes secret scan", "secret-scan.ps1 runs standalone from another directory", "secret-scan.ps1 runs
  standalone from repository root"), the standalone scan exits 1 with
  `packages/encryption/src/kdf.ts:30:generic_assignment`, and
  `ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline` exits 1 with `secrets=fail
  E_SECRETS_FOUND`. Root cause: a local variable named `password` was assigned the 16-character identifier
  `encodePassphrase`, which matches the generic assignment heuristic; because the scan uses `git ls-files`,
  the pre-commit review and report saw 54/54 while the new files were still untracked. All other gate items were green: encryption typecheck exit 0
  and 36 tests; web 107 tests/lint/typecheck/build exit 0; contracts up to date; `STRUCTURE OK`; lockfile
  delta is `hash-wasm@4.13.0` plus new importer and peer-suffix normalization only. T-040 is not
  `VERIFIED`; the fix must not weaken the scan or add a file-level allowlist entry.
- **Manager note (2026-12-15, activation):** T-006 closed via T-0061/T-0061A (RV-055 PASS; Manager gate),
  so both dependencies are `VERIFIED`. OQ-005/OQ-019 are answered in writing by the owner's D-010
  decision (2026-12-13): architecture approved, KDF parameters and library validated at implementation,
  no passphrase recovery in the MVP. The prompt therefore requires the coder to select an audited Argon2
  WASM library, record exact parameters/library/license/rationale, and validate with published vectors
  and a measured KDF benchmark; the independent reviewer validates that choice. No owner decision is
  pending for T-040.
- **Objective:** Implement the client-only vault cryptography: Argon2id KEK, wrapped vault key,
  per-record HKDF, AES-256-GCM.
- **Requirements:** FR-VAULT-002/003/007/009, NFR-SEC-013, D-010, PRIVACY.md §5
- **Scope:** Argon2 WASM in Web Worker; key wrapping; HKDF; encrypt/decrypt; header; AAD; versioning;
  known-answer tests; boundary test that server code cannot import the package.
- **Allowed paths:** `packages/encryption/**`, `apps/web/**` tests, `pnpm-lock.yaml`,
  `reports/implementation/T-040.md`; root `package.json` only if a workspace script is strictly required
- **Out of scope:** IndexedDB storage (T-041), UI (T-042), import/export bundle (T-043), CI pipeline
  changes (`scripts/**`, `.github/**`), server/AI service code, deployment.
- **Acceptance criteria:** Round-trip works; wrong passphrase fails; tampering fails; nonce unique;
  passphrase change re-wraps; weak KDF parameters rejected on import; no key transmission; no custom crypto;
  package is client-only; all tests and the KDF benchmark pass and are reported honestly.
- **Required tests:** Known-answer vectors (published sources cited); round-trip; wrong pass; tamper
  (header/record/AAD/tag/nonce/ciphertext); weak-parameter rejection; nonce uniqueness; rewrap; worker
  protocol; import boundary (positive + negative fixture); no-network/no-secret-logging static checks;
  KDF timing benchmark.
- **Privacy/security:** Keys/passphrase never logged or sent; memory-only; audited library only; synthetic
  test passphrases only; no telemetry or CDN fetch.
- **Performance:** Target 500–1000ms KDF on reference device; measure and report, don't assume. Browser
  timing is measured separately (T-042/T-017) and recorded `NOT RUN` here if not executed.
- **Deliverables:** Crypto package, tests, KDF benchmark report section,
  `reports/implementation/T-040.md`.

#### T-0401 — Secret-scan clean-tree correction and createVault parameter validation

- **Status:** `VERIFIED` (Manager gate 2026-12-15 after RV-058 PASS; code fix commit `7a03aa0`)
- **Prompt:** `prompts/fix-T-040-01.md`; correction `prompts/fix-T-0401-01.md`
- **Parent:** T-040 (`VERIFIED` via RV-058; earlier RV-056 PASS failed the post-commit gate)
- **Source findings:** `MG-056-001` (Manager gate: secret scan fails on the committed tree),
  `MG-057-001` (Manager gate after RV-057: the implementation report itself quotes the pre-fix literal),
  `RV56-SUG-001` (createVault accepts unvalidated KDF parameters; carried as required),
  `RV57-SUG-001` (carried into T-041 as required scope)
- **Dependencies:** T-040 implementation present at HEAD `b44f3a9`; T-002, T-006 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-0401.md`
- **Review:** `reports/reviews/RV-057.md` (FAIL at the time: `RV57-BLK-001` Manager-owned planning-doc lines
  quoted the pre-fix literal; `RV57-SUG-001` createVault normalizes an injected `algorithm` field), then
  `reports/reviews/RV-058.md` (**PASS**, 0 blockers / 0 should-fix / 0 suggestions; all five ACs verified).
  Manager resolved `RV57-BLK-001` by rewording `NOTES.md`/`REVIEW.md`; `RV57-SUG-001` is carried into T-041
  as required scope.
- **Objective:** Restore a clean secret-scan result on the committed tree without weakening detection or
  adding a file-level allowlist entry, and make `createVault` validate KDF parameters before derivation so
  the public API cannot produce a header that `validateHeader` rejects.
- **Requirements:** NFR-SEC-012, NFR-SEC-013, FR-VAULT-002, D-010, PRIVACY.md §5
- **Scope:** Rename/restructure the `kdf.ts` local that trips `generic_assignment`; factor and reuse the
  KDF parameter bounds validator in `createVault`; regression tests; no behavior change to crypto, formats,
  error codes, or the public shape beyond the added validation.
- **Allowed paths:** `packages/encryption/src/**`, `packages/encryption/tests/**`,
  `packages/encryption/README.md`, `reports/implementation/T-0401.md`
- **Out of scope:** `scripts/**`, `.github/**`, `services/**`, `apps/web` application code, secret-scan
  allowlist or pattern changes, dependency/lockfile changes, new crypto features, storage/UI work, hosted
  execution.
- **Acceptance criteria:** `secret-scan.ps1` exits 0 with `OK` on the tracked tree and from a temp
  directory; `tests.ps1` returns 54/54; the offline subset exits 0 with `secrets=pass`; no allowlist entry
  or pattern change was added; `createVault` rejects sub-minimum/unknown KDF parameters before calling the
  derive function with `E_VAULT_WEAK_KDF`/`E_VAULT_FORMAT`; valid minimum and default parameters still
  create and unlock a vault; existing 36 tests still pass (suite may grow); typecheck/web/contracts/
  structure baselines unchanged; new/untracked files are explicitly scanned with the standalone script
  before reporting (because `git ls-files` skips them).
- **Required tests:** `scripts/ci/secret-scan.ps1`; `scripts/ci/tests.ps1`;
  `ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline`; encryption typecheck/test; weak-param
  `createVault` cases with a derive spy proving no derivation; minimum/default success; web/contracts/
  structure regression.
- **Privacy/security:** Value-free findings; synthetic fixtures only; detection must not be weakened; no
  secret values in output.
- **Performance:** Informational only.
- **Deliverables:** Corrected `kdf.ts`/`vault.ts` and tests, `reports/implementation/T-0401.md`.

#### T-0401A — T-0401 report rewording and final gate evidence

- **Status:** `VERIFIED` (Manager gate 2026-12-15 after RV-058 PASS; report-only correction)
- **Prompt:** `prompts/fix-T-0401-01.md`
- **Parent:** T-0401 (`VERIFIED`; `RV57-BLK-001` was resolved by the Manager in the planning documents)
- **Source finding:** `MG-057-001` (the T-0401 implementation report quotes the pre-fix literal and would
  fail the committed-tree secret scan)
- **Dependencies:** T-0401 code changes; T-002, T-006 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-0401.md` (rewrite only; no code change)
- **Review:** `reports/reviews/RV-058.md` (**PASS**; no findings; explicit report scan clean, 54/54, subset
  exit 0 with `secrets=pass`, encryption 53, web 107, contracts/structure green)
- **Objective:** Reword the one pre-fix source quote in `reports/implementation/T-0401.md` so it no longer
  matches the unchanged secret-scan heuristic, mark the report `IMPLEMENTED`, and record the final gate
  evidence now that the Manager-owned planning documents are clean.
- **Requirements:** NFR-SEC-012, NFR-SEC-013
- **Scope:** Report wording/status/evidence only. No source, test, script, allowlist, pattern, dependency,
  or lockfile change.
- **Allowed paths:** `reports/implementation/T-0401.md`
- **Out of scope:** Everything else, including `packages/encryption/**`, `scripts/**`, planning documents.
- **Acceptance criteria:** The report no longer matches `generic_assignment` (explicit-path scan of the
  report is clean); report status `IMPLEMENTED`; evidence shows the tracked-tree scan `OK`, `tests.ps1`
  54/54, offline subset exit 0 with `secrets=pass`, encryption 53 tests, web 107 tests/lint/typecheck/build,
  contracts and `STRUCTURE OK`; only the report changed; no Git write.
- **Required tests:** `scripts/ci/secret-scan.ps1` (tree) and an explicit-path scan including the report;
  `scripts/ci/tests.ps1`; offline subset; encryption typecheck/test; web regression; contracts; structure.
- **Privacy/security:** Value-free output; no secret values; detection not weakened.
- **Performance:** Informational only.
- **Deliverables:** Corrected `reports/implementation/T-0401.md`.

#### T-041 — Vault storage adapter and record schema

- **Status:** `VERIFIED` (2026-12-16: RV-059 PASS; the Manager-gate failure `MG-059-001` was corrected by
  T-0411, re-reviewed PASS as RV-060, and the Manager gate on the corrected tree passed every item)
- **Prompt:** `prompts/task-041.md`; correction `prompts/fix-T-041-01.md`
- **Implementation:** `reports/implementation/T-041.md` (commit `e4e9f39`; corrected by T-0411)
- **Review:** `reports/reviews/RV-059.md` (PASS; 1 suggestion `RV59-SUG-001`, fixed in T-0411);
  `reports/reviews/RV-060.md` (PASS; 0 findings; covers T-0411 and the corrected T-041 tree)
- **Manager gate note (2026-12-16):** the first gate run on `e4e9f39` failed on a non-deterministic web
  suite: `pnpm --filter @applysmart/web test` failed **3 of 10** consecutive full-suite runs in
  `src/features/vault/adapter.test.ts > fails safely on mutated ciphertext with E_VAULT_TAMPERED`
  (line 353), with `promise resolved "'SYNTHETIC_SECRET_TEXT'" instead of rejecting`. Root cause was a
  test defect, not a crypto defect: the mutation rewrote the **last** base64url character
  (`slice(0, -1)` + `endsWith("A") ? "B" : "A"`), but canonical `btoa` encoding zeroes the final
  character's padding bits, so the last character is always `A`–`D` and an `A`↔`B` swap usually decoded
  to the identical byte string — decryption then correctly succeeded. The reviewer's single-run
  "adversarial tests pass" conclusion was a ~50% artifact. All other gate items passed on `e4e9f39`
  (encryption typecheck exit 0 and 54 tests; tree scan `OK`; `tests.ps1` 54/54; offline subset exit 0;
  web lint/typecheck/build exit 0; contracts up to date; `STRUCTURE OK`; lockfile delta limited to
  `dexie@4.4.7`, `fake-indexeddb@6.2.9`, the workspace link, and peer-suffix normalization). After the
  T-0411 correction the full gate passed: web **10/10** consecutive runs at 19 files / **138 tests**, web
  typecheck/lint/build exit 0, encryption typecheck exit 0 and **54 tests**, tree and 3-untracked-file
  scans `OK`, `tests.ps1` 54/54, offline subset exit 0 (`secrets=pass`), contracts up to date,
  `STRUCTURE OK`. T-041 is `VERIFIED`; the T-0411 correction is verified in the same gate.
- **Objective:** Persist encrypted vault records in IndexedDB with versioned schema and lock state.
- **Requirements:** FR-VAULT-004/006, NFR-SEC-013
- **Dependencies:** T-040, T-0401 (`VERIFIED`)
- **Required carry (2026-12-15):** `RV57-SUG-001` — make `createVault` validate the exact
  `KdfParameters` shape instead of injecting `algorithm` into a spread, so a caller-supplied extra
  `algorithm` field is rejected rather than silently normalized; add the matching regression test. This
  is required scope, not optional. **Completed by T-041** (`validateKdfParameterShape`, 15 derive-spy
  cases; RV-059 independently verified).
- **Scope:** Dexie schema; meta/records; CRUD; record types; migrations; lock state; ciphertext-only
  inspection; tests with fake IndexedDB.
- **Allowed paths:** `apps/web/src/features/vault/**`, `packages/encryption/**`, tests
- **Out of scope:** UI screens (T-042), import/export bundle (T-043), tool integration (T-044).
- **Acceptance criteria:** Only ciphertext/header stored; CRUD works; versioning; corrupted record
  fails safely; lock clears keys; no plaintext labels.
- **Required tests:** Round-trip; at-rest inspection; CRUD; migration; corruption; lock.
- **Privacy/security:** Client-only; no network.
- **Performance:** Measure read/write for 100 records.
- **Deliverables:** Storage adapter, tests,
  `reports/implementation/T-041.md`.

#### T-0411 — Deterministic tamper test and saveHeader vault-integrity rule

- **Status:** `VERIFIED` (2026-12-16: RV-060 PASS with 0 findings; Manager gate on the corrected working
  tree passed every documented item)
- **Prompt:** `prompts/fix-T-041-01.md`
- **Parent:** T-041 (`VERIFIED` together with this correction; review RV-059 PASS)
- **Source findings:** `MG-059-001` (Manager gate: non-deterministic web suite — the tampered-ciphertext
  test mutated only the final base64url character, which can be a no-op), `RV59-SUG-001` (`saveHeader` could
  overwrite the header while older records remained → silent orphan ciphertext; carried as required)
- **Dependencies:** T-041 implementation at HEAD `e4e9f39`; T-040/T-0401 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-0411.md`
- **Review:** `reports/reviews/RV-060.md` (PASS; 0 blockers / 0 should-fix / 0 suggestions; includes ten
  consecutive full-suite runs)
- **Manager gate note (2026-12-16, corrected tree, clean `git status` for code):** web suite **10/10**
  consecutive runs, each 19 files / **138 tests**; web typecheck/lint/build exit 0; encryption typecheck
  exit 0 and **54 tests**; tree secret scan `OK`; explicit scan of the 3 untracked files `OK`;
  `tests.ps1` 54/54; offline subset exit 0 (`structure`/`contracts`/`web`/`secrets`/`lockfile` all pass,
  `secrets=pass`); `Contracts are up to date.`; `STRUCTURE OK`. The adapter was read directly: `create`
  checks `meta.get(1)` and `records.count()`; `rewrap` runs `requireKey` before any DB access, requires an
  existing same-version header, and decrypts one stored envelope before writing; `replace` clears both
  stores and writes the header inside one Dexie `rw` transaction; the WebCrypto verification deliberately
  sits outside the write transaction (Dexie auto-commit). The tamper helper decodes with
  `Buffer.from(value, "base64url")`, XORs `0x01`, re-encodes, and asserts decoded bytes, encoding, and
  re-decode all differ. No crypto/format/schema/dependency/lockfile change; no key fingerprint added.
- **Objective:** Make the vault corruption test deterministic and non-vacuous by flipping a decoded
  ciphertext byte, and make `saveHeader` refuse to silently orphan records by requiring explicit
  `create` / `rewrap` / `replace` semantics.
- **Requirements:** NFR-SEC-013, FR-VAULT-004/005, PRIVACY.md §5
- **Scope:** `apps/web/src/features/vault/**` test + adapter changes and `reports/implementation/T-0411.md`.
  No schema-version, envelope, crypto, dependency, or lockfile change.
- **Allowed paths:** `apps/web/src/features/vault/**`, `reports/implementation/T-0411.md`
- **Out of scope:** `packages/encryption/**`, `apps/web` app routes/UI/server, `scripts/**`, planning
  documents, dependency or lockfile changes.
- **Acceptance criteria:** The tamper test decodes, flips a significant byte, re-encodes, asserts the
  decoded bytes differ, and covers all three base64 length classes; 10 consecutive full web-suite runs all
  pass; `saveHeader` implements explicit modes (`create` rejects when a header or records exist, `rewrap`
  verifies the same vault key by decrypting one stored record and rejects a different key without writing,
  `replace` clears both stores and writes the new header in one transaction) with negative tests; all
  existing baselines unchanged.
- **Required tests:** 10 consecutive `pnpm --filter @applysmart/web test` runs; adapter/tamper/saveHeader
  negative matrix; encryption 54; CI fixtures 54/54; offline subset; tree + explicit untracked secret
  scan; web lint/typecheck/build; contracts; structure.
- **Privacy/security:** No key material in IndexedDB or errors; no orphaning of ciphertext; tests must
  actually tamper; no allowlist or pattern change.
- **Performance:** Informational only; no new benchmark.
- **Deliverables:** Corrected `adapter.ts`/tests, `reports/implementation/T-0411.md`.

#### T-042 — Vault lifecycle UI and auto-lock

- **Status:** `VERIFIED` (2026-12-16: RV-061 code ACs PASS; RV-062 resolved the T-0421 findings; RV-063
  closed `RV61-BLK-001` deployment; Manager final gate on the working tree)
- **Prompt:** `prompts/task-042.md`; corrections `prompts/task-005B.md` and `prompts/fix-T-042-01.md`
- **Implementation:** `reports/implementation/T-042.md` (commit `d7cac3e`; PARTIAL snapshot noting the
  then-blocked deploy) + `reports/implementation/T-0421.md` (`59de1e8`) +
  `reports/implementation/T-005B.md`
- **Review:** `reports/reviews/RV-061.md` (FAIL; 1 blocker, 1 should-fix, 2 suggestions) +
  `reports/reviews/RV-062.md` (PASS for T-0421; 0 findings) + `reports/reviews/RV-063.md` (PASS for
  T-005B; `RV61-BLK-001` closed)
- **Manager gate note (2026-12-16):** independently reproduced the code/test gates on HEAD `d7cac3e`:
  web unit suite 5/5 consecutive runs at 23 files / **159 tests**; web typecheck/lint/build exit 0 with
  `○ /vault` in the route table; real-Chromium E2E 3/3 consecutive runs at **20 tests** each (my batch
  was green; RV-061's earlier batch had 2 unattributed failures and 9 green runs afterwards — kept as
  T-0421 required scope); encryption typecheck exit 0 and **54 tests**; tree and explicit untracked
  secret scans `OK`; CI fixtures **54/54**; offline subset exit 0 (`secrets=pass`); contracts up to
  date; `STRUCTURE OK`. The mandatory deployment gate fails: `docker compose build web` exits 1 with
  `Turbopack build failed with 2 errors: Module not found: Can't resolve '@applysmart/encryption'`
  because `apps/web/Dockerfile` copies only `apps/web` in the deps and builder stages, so the
  `@applysmart/encryption` workspace package (TS source via `exports`) is absent from the image build
  context. The running Mode A stack is healthy but serves the pre-T-042 image (`/health` 200,
  `/vault` 404). This is an infrastructure gap, not a T-042 code defect, so it is split into **T-005B**
  (Platform: web image build context). The code findings are split into **T-0421** (auto-lock must clear
  passphrase fields; honest post-persist/post-unlock error states; E2E failure attribution). T-042 is not
  `VERIFIED`.
- **Manager gate note (2026-12-16, second pass on `59de1e8`):** T-0421 is `VERIFIED` — its code and test
  gates pass independently (unit 5/5 at 24 files / 166 tests; typecheck/lint/build exit 0 with `/vault`;
  E2E 10/10 at 21 tests each with per-run artifacts outside the repo; encryption 54; tree scan `OK`;
  CI 54/54; offline subset exit 0; contracts up to date; `STRUCTURE OK`), and `RV61-SF-001`,
  `RV61-SUG-001/002` are fixed. `docker compose build web` still exits 1 with `Module not found: Can't
  resolve '@applysmart/encryption'` (Dockerfile unchanged) and the running stack still returns `/vault`
  404, so T-042 stays `BLOCKED` on `RV61-BLK-001` → **T-005B** (the only `READY` task), then redeploy and
  final independent re-review of the deployed vault.
- **Manager gate note (2026-12-16, final pass after T-005B/RV-063):** T-042 is `VERIFIED`. All findings
  are closed (`RV61-SF-001`/`RV61-SUG-001/002` by T-0421 + RV-062; `RV61-BLK-001` by T-005B + RV-063).
  Manager gate on the working tree: `docker compose build web` exit 0 (16 cached steps, 0 pulls);
  `web`/`ai`/`redis` healthy, restart counts 0, only `127.0.0.1:3000` published; `/health` 200; `/vault`
  200 with the heading, opt-in copy, and verbatim warning; security headers present (CSP is T-045);
  runtime KDF/WASM/error-code assets present; web→AI internal health 200; build history/web logs clean;
  contracts up to date, `STRUCTURE OK`, tree and explicit untracked scans `OK`, CI 54/54, offline subset
  exit 0; real-Chromium smoke on the deployed container passed (create → reload locked → unlock, warning
  visible, no phrase in storage, 0 console errors). T-043 is now `READY`. Verification is against the
  working tree; if the owner's commit differs, verification is void.
- **Dependency revision (2026-12-16, Manager):** T-028 is removed from this task's dependencies. Rationale:
  the vault lifecycle UI is client-only and has no job, progress, cancellation, or session-deletion surface
  (T-028's scope); it lives in an independent `(vault)` route group behind the existing root `AppShell`;
  and T-028 is itself gated behind T-025 → T-024 → T-010/`OQ-021`, so keeping the dependency would stall
  the vault path with no technical benefit. Not weakened: T-028 keeps its full scope for the tools, T-042's
  acceptance criteria and browser evidence are unchanged, and T-044 (vault integration with tools) owns
  the later shell reconciliation. Authorized under `AGENTS.md` §2 (Manager owns sequencing and may authorize
  a dependency in writing).
- **Objective:** Create/unlock/lock the vault, change the passphrase, and enforce auto-lock with clear
  warnings.
- **Requirements:** FR-VAULT-001/002/003/005/008/010
- **Dependencies:** T-0411, T-041 (`VERIFIED`)
- **Required carry (2026-12-16):** use the T-0411 `saveHeader` modes explicitly — first-time creation uses
  `create` (or explicit `clearVault` + `create`), passphrase change uses `rewrap`, and creating a new vault
  over existing data must never silently orphan ciphertext; add a UI-level regression test for the
  serialized `saveHeader` behavior determined by T-0411 (exact option names may differ; semantics are
  binding).
- **Required browser evidence (2026-12-16):** this task carries the vault chain's deferred browser
  evidence. Run real Chromium via the existing Playwright setup (browsers already installed) against
  `next dev` on `127.0.0.1:3100`: create, unlock, manual lock, idle auto-lock, wrong passphrase, passphrase
  change (`rewrap`) with records intact, reload persistence, and an at-rest/network assertion that no
  plaintext or passphrase leaves the browser. `fake-indexeddb` alone is not acceptable evidence.
- **Scope:** Create/unlock/lock; idle auto-lock; passphrase change; warnings; a11y; error states;
  tests.
- **Allowed paths:** `apps/web/src/app/(vault)/**`, `apps/web/src/features/vault/**`,
  `packages/ui/**`, tests
- **Out of scope:** Import/export (T-043), tool prefill (T-044).
- **Acceptance criteria:** No recovery warning before creation; auto-lock works; lock requires
  passphrase; wrong passphrase handled; passphrase change works; no key network/log; keyboard
  accessible.
- **Required tests:** Playwright create/unlock/lock/change; idle timer; wrong pass; no network;
  localStorage inspection.
- **Privacy/security:** Passphrase never leaves browser; clear warnings.
- **Performance:** No target; KDF time surfaced.
- **Deliverables:** Vault UI, tests,
  `reports/implementation/T-042.md`.

#### T-0421 — Vault lifecycle corrections: lock clearing, honest errors, E2E attribution

- **Status:** `VERIFIED` (RV-062 PASS + Manager gate on `59de1e8`, 2026-12-16)
- **Prompt:** `prompts/fix-T-042-01.md`
- **Parent:** T-042 (`VERIFIED` 2026-12-16 after T-005B)
- **Source findings:** `RV61-SF-001` (SHOULD FIX — idle/pagehide auto-lock leaves passphrase fields
  populated), `RV61-SUG-002` (required carry — post-persist/post-unlock storage errors are reported as
  "Nothing was saved"/"Incorrect passphrase"), `RV61-SUG-001` (required carry — E2E failures could not be
  attributed because artifacts are lost between runs) — **all three resolved**
- **Implementation:** `reports/implementation/T-0421.md` (commit `59de1e8`; IMPLEMENTED)
- **Review:** `reports/reviews/RV-062.md` (PASS; 0 blockers, 0 should-fix, 0 suggestions)
- **Manager verification (2026-12-16 on `59de1e8`):** unit 5/5 consecutive runs at 24 files /
  **166 tests**; web typecheck/lint/build exit 0 with `○ /vault`; real-Chromium E2E 10/10 consecutive
  runs at **21 tests** each (outputs in per-run dirs under `%TEMP%\opencode\t0421-manager`, no failure
  artifacts) and `next-env.d.ts` restored clean by the final `next build`; encryption typecheck exit 0 and
  **54 tests**; tree secret scan `OK`; CI fixtures **54/54**; offline subset exit 0; contracts up to date;
  `STRUCTURE OK`. Commit `59de1e8` is mislabeled "Implement T-005B…" (see T-005B note).
- **Dependencies:** T-042 implementation at `d7cac3e`; T-0411/T-041 (`VERIFIED`)
- **Objective:** Make auto-lock clear every passphrase field, report storage/summary failures honestly
  instead of mislabelling them, and make the browser suite attributable and deterministic.
- **Requirements:** FR-VAULT-003/008/009, NFR-A11Y-001-003, PRIVACY.md §5
- **Scope:** `apps/web/src/features/vault/**` (session/UI/tests), `apps/web/e2e/vault.spec.ts`,
  `apps/web/playwright.config.ts` (artifact/output settings only), `reports/implementation/T-0421.md`.
  No crypto, adapter-mode, schema, dependency, lockfile, Dockerfile, or planning-document change.
- **Allowed paths:** `apps/web/src/features/vault/**`, `apps/web/e2e/**`,
  `apps/web/playwright.config.ts`, `reports/implementation/T-0421.md`
- **Out of scope:** `apps/web/Dockerfile` and deployment (T-005B), `packages/encryption/**`, new features,
  retries or weakened assertions.
- **Acceptance criteria:** Idle and pagehide auto-lock clear all phrase/confirmation fields (unit +
  browser); create after a successful persist but failed summary keeps the vault unlocked and says so;
  create with a failed persist still says nothing was saved and zeroizes the fresh key; unlock with a
  correct phrase but failed summary does not claim "Incorrect passphrase"; change-phrase failures are
  mapped the same way; ten consecutive real-Chromium runs pass with artifacts preserved on any failure;
  all baselines unchanged.
- **Required tests:** web unit 5 consecutive runs; web typecheck/lint/build; E2E 10 consecutive runs with
  failure artifacts kept; encryption 54; CI fixtures 54/54; offline subset; tree + explicit untracked
  secret scans; contracts; structure; final `next build` to restore `next-env.d.ts` (`MG-060-001`).
- **Privacy/security:** No phrase/key/plaintext in storage, logs, artifacts, or network; failure artifacts
  must contain no real data and be stored outside the repository.
- **Performance:** Informational only.
- **Deliverables:** Corrected session/UI/tests/config, `reports/implementation/T-0421.md`.

#### T-043 — Vault encrypted import/export and deletion

- **Status:** `VERIFIED` (2026-12-16: RV-064 verified all ACs except the ten-run E2E gate; RV-065
  PASS closed `RV64-SF-001`; Manager gate on HEAD `bd3ea7b`; deployed build verified)
- **Prompt:** `prompts/task-043.md`; fix `prompts/fix-T-043-01.md`
- **Dependencies:** T-0411, T-042 (`VERIFIED`)
- **Implementation:** `reports/implementation/T-043.md` (commit `bd3ea7b`, on `59de1e8`; IMPLEMENTED)
- **Review:** `reports/reviews/RV-064.md` (FAIL; 0 blockers, 1 should-fix `RV64-SF-001`, 0
  suggestions) + `reports/reviews/RV-065.md` (PASS for T-0431, `RV64-SF-001` resolved, 0 findings)
- **Manager gate note (2026-12-16):** RV-064 verified the bundle format/validation, replace/merge
  invariants, deletion, a11y, privacy/at-rest, unit 5/5 at 27 files / **182 tests**, typecheck/lint/
  build, contracts/structure, tree + 8 untracked secret scans `OK`, CI 54/54, offline subset exit 0,
  and deployment; my deployed-container real-Chromium smoke passed (create → add record →
  metadata-only list → export bundle `bundleVersion: 1`, SHA-256 checksum, 1 record, no phrase/
  plaintext → confirmed record delete → confirmed vault delete → create state → replace import
  restores 1 record; 0 console errors). The only remaining T-043 finding at RV-064 time was
  `RV64-SF-001` (ten-run E2E gate failed at run 8 in the pre-existing `intake.spec.ts` keyboard test:
  `[aria-live="polite"]` stayed `""` for the 5 s assertion during extraction — a cold-compile/
  hydration race in the spec, not a T-043 flow). **T-0431** fixed it test-side (RV-065 PASS) and the
  Manager gate on `bd3ea7b` reproduced **10/10** consecutive full-suite real-Chromium E2E runs at 28
  tests each with per-run artifacts outside the repo, so **T-043 is `VERIFIED`**. Verification is
  against `bd3ea7b`; if the owner changes the tree, it is void.
- **Prompt scope note (2026-12-16, Manager):** the prompt authorizes the minimal metadata-only record
  list/add surface needed to make record deletion and bundle round-trips usable in T-043 (tool-specific
  editors/prefill stay T-044), explicit adapter additions inside `features/vault` that keep the T-0411
  `saveHeader` modes intact (no Dexie schema version bump or new store), allowed paths
  `apps/web/src/features/vault/**`, `packages/encryption/**`, `apps/web/src/app/(vault)/**`,
  `apps/web/e2e/**`, `reports/implementation/T-043.md`, a client-only versioned bundle
  (header + encrypted records + deterministic SHA-256 checksum; no plaintext), merge/replace import with
  the no-orphan carry, confirmed record/vault deletion with warnings, 5× unit + 10× real-Chromium E2E
  runs with per-run artifacts, a 100-record bundle size/time measurement, and local `web` rebuild
  redeploy evidence (`/health` 200, `/vault` 200, loopback port only).
- **Objective:** Export/import an encrypted vault bundle and delete records or the whole vault.
- **Requirements:** FR-VAULT-005/006
- **Dependencies:** T-0411, T-042
- **Required carry (2026-12-16):** import replace/merge must preserve the T-0411 no-orphan invariant:
  snapshot the current vault identity before importing, use explicit `replace` (clear both stores + write
  the new header in one transaction) only after confirmed user intent, and reject imports whose header
  cannot decrypt at least one bundled record rather than writing a mismatched header over existing
  records. Merging must re-encrypt under the current vault key, never store records it cannot decrypt.
- **Scope:** Versioned bundle; checksum; import validation; merge/replace; record/vault deletion;
  confirmation; tests.
- **Allowed paths:** `apps/web/src/features/vault/**`, `packages/encryption/**`, tests
- **Out of scope:** Plaintext export, server sync, recovery key.
- **Acceptance criteria:** Round-trip works; tampered/weak bundle rejected; delete record/vault
  irreversible; no plaintext bundle; warnings.
- **Required tests:** Round-trip; tamper; wrong pass; weak KDF; merge/replace; deletion; no network.
- **Privacy/security:** Encrypted only; user-controlled file.
- **Performance:** Measure bundle size/time for 100 records.
- **Deliverables:** Import/export/delete, tests,
  `reports/implementation/T-043.md`.

#### T-0431 — Deterministic intake E2E cold-start/hydration wait

- **Status:** `VERIFIED` (2026-12-16: RV-065 PASS + Manager gate on `bd3ea7b`)
- **Prompt:** `prompts/fix-T-043-01.md`
- **Parent:** T-043 (`VERIFIED` 2026-12-16 after T-0431)
- **Source finding:** `RV64-SF-001` (SHOULD FIX — the mandatory ten-consecutive E2E gate failed at run 8
  in the pre-existing `intake.spec.ts` keyboard test; `[aria-live="polite"]` stayed `""` for 5 s during
  client-side extraction) — **resolved**
- **Dependencies:** T-043 implementation in the working tree on `59de1e8`; T-0411/T-042/T-0421/T-005B
  (`VERIFIED`, including the verified T-005B Dockerfile working-tree changes)
- **Implementation:** `reports/implementation/T-0431.md` (commit `bd3ea7b`; IMPLEMENTED)
- **Review:** `reports/reviews/RV-065.md` (PASS; 0 blockers, 0 should-fix, 0 suggestions)
- **Manager verification (2026-12-16 on `bd3ea7b`):** unit 5/5 consecutive runs at 27 files / **182
  tests**; typecheck/lint exit 0; dev cache (`apps/web/.next/dev`) cleared before run 1, then
  real-Chromium E2E **10/10** consecutive full-suite runs at **28 tests** each (31.3–33.6 s), per-run
  artifacts in `%TEMP%\opencode\t0431-manager\run-1..10`, zero failure artifacts; final `next build`
  exit 0 with `○ /vault` and `next-env.d.ts` restored clean; encryption typecheck 0 and **54 tests**;
  contracts up to date; `STRUCTURE OK`; tree secret scan `OK` (no untracked files); CI fixtures
  **54/54**; offline subset exit 0 (`secrets=pass`). The fix adds a hydration-ready wait (React
  props/fiber marker on `#pdf-file`) and a concrete successful `pdf.worker` response wait (60 s bound
  justified by cold-start measurements) before the existing live-region assertion; no sleep, retry,
  skip, deleted case, or production/config change. No deployment needed (test-only); running Mode A
  stack unchanged and healthy.
- **Objective:** Replace the intake spec's 5 s live-region text race with a wait for a specific
  observable hydration/extraction state/event, without production-code changes, sleeps, retries, skips,
  or blind timeout inflation; prove ten consecutive green full-suite E2E runs.
- **Requirements:** `prompts/task-043.md` §6.2/§7 (ten consecutive E2E runs), `AGENTS.md` §3.8 (tests
  deterministic, no weakened assertions)
- **Scope:** `apps/web/e2e/**` (primarily `intake.spec.ts`), `reports/implementation/T-0431.md`.
- **Allowed paths:** `apps/web/e2e/**`, `reports/implementation/T-0431.md`
- **Out of scope:** any production/application code (including vault code and `playwright.config.ts`),
  dependencies/lockfile, Docker/Compose, planning documents, deployment (test-only fix; no rebuild).
- **Acceptance criteria:** Root cause evidenced from the failure/artifacts; deterministic test-side wait
  tied to a specific state/event with original assertions preserved (keyboard focus, attached live
  region, extraction announced, extracted text); ten consecutive full-suite E2E runs green (28 tests
  each) with per-run artifacts; unit 5×182, typecheck/lint/build, encryption 54, contracts, structure,
  secret scans, CI 54/54, offline subset all green; only allowed files changed; report complete.
- **Required tests:** ten consecutive `pnpm --filter @applysmart/web test:e2e` with per-run
  `APPLYSMART_E2E_OUTPUT` dirs outside the repo (cold dev cache cleared before run 1); web unit ×5;
  web typecheck/lint/build (build after E2E to restore `next-env.d.ts`, `MG-060-001`); encryption 54;
  contracts; structure; tree + explicit untracked secret scans; CI fixtures 54/54; offline subset.
- **Privacy/security:** Synthetic fixtures only; no weakened privacy/security assertions; no secrets or
  real data.
- **Performance:** Informational only; no new benchmark.
- **Deliverables:** Corrected intake E2E spec (+ any tested helper), `reports/implementation/T-0431.md`.

#### T-044 — Vault integration with tools (opt-in)

- **Status:** `TODO`
- **Objective:** Let users explicitly load/save profile, answers, and resumes from the vault without
  silent writes.
- **Requirements:** FR-VAULT-004/010, FR-GEN-007
- **Dependencies:** T-039, T-042, T-043
- **Scope:** Opt-in save/load; prefill; record selection; consent; no vault required; tests.
- **Allowed paths:** `apps/web/src/features/**`, `packages/ui/**`, tests
- **Out of scope:** Automatic sync, server storage, background writes.
- **Acceptance criteria:** Tools work without vault; every write is explicit; user can choose records;
  no silent save; lock state respected; no server transmission.
- **Required tests:** No-vault journey; save/load; cancel; lock; no network; cross-tool.
- **Privacy/security:** User control; minimal data.
- **Performance:** No unmeasured target.
- **Deliverables:** Integration, tests,
  `reports/implementation/T-044.md`.

#### T-045 — CSP, XSS hardening, and vault threat tests

- **Status:** `TODO`
- **Objective:** Harden the browser origin against XSS and verify vault confidentiality controls.
- **Requirements:** NFR-SEC-013, TM-025/026/030
- **Dependencies:** T-040, T-041, T-042, T-043, T-044
- **Scope:** Strict CSP; Trusted Types; safe rendering; dependency audit; XSS corpus; auto-lock test;
  no third-party scripts; tests.
- **Allowed paths:** `apps/web/**`, `packages/ui/**`, `packages/encryption/**`, tests,
  `infrastructure/**` (headers)
- **Out of scope:** WAF, external scanner integration, server-side sanitization of model output.
- **Acceptance criteria:** CSP blocks inline/third-party scripts; XSS payloads render inert; no
  unsafe HTML; vault keys not exposed in storage/network/logs; auto-lock works.
- **Required tests:** Playwright XSS corpus; CSP header; Trusted Types; network/storage inspection;
  dependency audit.
- **Privacy/security:** Critical residual-risk control.
- **Performance:** CSP overhead not measured; no claim.
- **Deliverables:** Hardening, tests,
  `reports/implementation/T-045.md`.

---

### Phase 5 — Hardening and release

#### T-046 — Security test suite: cross-session, injection, auth, abuse

- **Status:** `TODO`
- **Objective:** Consolidate adversarial tests across the MVP boundaries.
- **Requirements:** NFR-SEC-003/004/009/010/014/015, NFR-PRIV-008, TM-001-TM-037, TM-049-TM-052
- **Dependencies:** T-025, T-029, T-039, T-045
- **Scope:** Cross-session IDOR; forged/expired cookies; CSRF; internal auth/replay; queue poisoning;
  injection corpus; XSS; rate limits (including D-042 HMAC IP spoofing/rotation/concurrency/privacy
  adversarial tests); log leakage; port/route inventory; container config.
- **Allowed paths:** `services/ai/tests/**`, `apps/web/**` tests, `scripts/security/**`,
  `reports/implementation/T-046.md`
- **Out of scope:** External penetration test, Phase 2 integrations.
- **Acceptance criteria:** All tests pass; no P0/P1 findings; failures are actionable; tests are
  deterministic and network-free.
- **Required tests:** Full matrix above; negative cases; sentinel leaks; port scan.
- **Privacy/security:** Uses synthetic sentinels only.
- **Performance:** N/A or measure only.
- **Deliverables:** Security suite, report,
  `reports/implementation/T-046.md`.

#### T-047 — Privacy lifecycle audit and deletion verification

- **Status:** `TODO`
- **Objective:** Independently verify retention, cleanup, logging, redaction, and vault privacy.
- **Requirements:** NFR-PRIV-001–012
- **Dependencies:** T-027, T-043, T-046
- **Scope:** Redis key/TTL audit; no persistence; session deletion; rate-limit raw-IP absence/key
  rotation/expiry (D-042); log/metric sentinel; redaction; vault at-rest/network; inference log
  inspection; report.
- **Allowed paths:** `reports/implementation/T-047.md`, `services/ai/tests/**`,
  `apps/web/**` tests, `scripts/privacy/**`
- **Out of scope:** Legal opinion, real user data.
- **Acceptance criteria:** Every privacy guarantee has evidence; failures documented; no unverified
  claim in the report.
- **Required tests:** Privacy test plan from `PRIVACY.md`; retention matrix; deletion partial case;
  no external network.
- **Privacy/security:** Core release gate.
- **Performance:** Cleanup lag measured.
- **Deliverables:** Privacy audit report, tests,
  `reports/implementation/T-047.md`.

#### T-048 — Performance and cost benchmark report

- **Status:** `TODO`
- **Objective:** Measure end-to-end performance, accuracy, token use, and cost on target hardware for
  each MVP tool.
- **Requirements:** NFR-PERF-001–006, NFR-COST-001–003
- **Dependencies:** T-017, T-039
- **Scope:** Per-tool p50/p95, queue wait, tokens, calls, retries, GPU/memory, structured-output
  validity, unsupported claims, cost assumptions; report.
- **Allowed paths:** `services/ai/evals/**`, `reports/benchmarks/**`, `scripts/benchmark.*`
- **Out of scope:** Marketing claims, load testing beyond documented concurrency.
- **Acceptance criteria:** Reproducible environment; dataset/prompt/model versions; raw data; failures;
  targets compared honestly; no unmeasured claim.
- **Required tests:** Benchmark script; repeated runs; environment capture; report schema.
- **Privacy/security:** Synthetic data; no prompt logs.
- **Performance:** This task measures; it does not assume.
- **Deliverables:** Benchmark report,
  `reports/implementation/T-048.md`.

#### T-049 — Dependency, container, and secret release gate

- **Status:** `TODO`
- **Objective:** Block release on high/critical vulnerabilities, leaked secrets, unpinned artifacts, or
  missing SBOM.
- **Requirements:** NFR-SEC-012/014/016
- **Dependencies:** T-006, T-046
- **Scope:** pnpm/pip audits; image scan; secret scan; SBOM; pinned digests; model artifact checks;
  license inventory; report.
- **Allowed paths:** `.github/workflows/**`, `scripts/security/**`, `reports/implementation/T-049.md`
- **Out of scope:** Fixing all findings in this task; create fix tasks.
- **Acceptance criteria:** No unresolved critical/high without documented acceptance; no secrets; all
  images/models pinned; SBOM produced.
- **Required tests:** Run scans; verify failure on a known-vulnerable fixture or rule.
- **Privacy/security:** No secrets in reports.
- **Performance:** N/A.
- **Deliverables:** Release gate, SBOM, report,
  `reports/implementation/T-049.md`.

#### T-050 — Production deployment hardening and runbook

- **Status:** `TODO`
- **Objective:** Make the Compose deployment production-safe and operable on the chosen host.
- **Requirements:** NFR-SEC-001/005/007/015, NFR-DEV-001/002, D-027
- **Dependencies:** T-005, T-049
- **Scope:** TLS proxy; security headers; port restrictions; non-root/read-only; secrets; Redis;
  resource limits; healthchecks; log rotation; backup/deletion policy; runbook; smoke tests.
- **Allowed paths:** `docker-compose.prod.yml`, `infrastructure/**`, `scripts/deploy/**`,
  `reports/implementation/T-050.md`
- **Out of scope:** Multi-host/HA, Kubernetes, cloud-specific IaC.
- **Acceptance criteria:** Only proxy publishes ports; TLS/headers pass; AI/Redis/inference
  unreachable; restart/cleanup works; runbook covers deploy, rotate, delete, incident, recover.
- **Required tests:** Deployment smoke; port scan; header scan; restart; cleanup; secret inspection.
- **Carried requirement (D-042/MG-066-001):** connect and independently verify trusted edge
  ingress, including isolation from direct/private callers, header overwrite, and absence of
  address/header logs before enabling proxy-derived rate limiting. Include supporting web adapter
  changes in the future T-050 prompt only if specifically authorized by the Manager.
- **Carried requirement (RV67-SUG-001):** document and verify that deployment generates the IP HMAC
  master with a CSPRNG. Reject known weak template placeholders during deployment preflight without
  printing values. Format validation alone does not establish random origin.
- **Privacy/security:** Production controls; no persistent data.
- **Performance:** Document hardware/concurrency; no unmeasured claim.
- **Deliverables:** Prod compose/overlay, runbook, report,
  `reports/implementation/T-050.md`.

#### T-051 — MVP release readiness review

- **Status:** `TODO`
- **Objective:** Independently determine whether the MVP meets its gates.
- **Requirements:** All MVP requirements; SPEC §6
- **Dependencies:** T-046, T-047, T-048, T-049, T-050
- **Scope:** Requirement traceability; gate verification; review reports; residual risks; go/no-go.
- **Allowed paths:** `reports/implementation/T-051.md`, `reports/reviews/**` (Tester)
- **Out of scope:** New features; fixing findings.
- **Acceptance criteria:** Every MUST traced to evidence; all gates pass or are explicitly waived by
  the owner; no open P0/P1; limitations stated.
- **Required tests:** Full suite; E2E journeys; security/privacy/benchmark report review.
- **Privacy/security:** Final gate.
- **Performance:** Review measured results, not targets.
- **Deliverables:** Readiness report and verdict recommendation,
  `reports/implementation/T-051.md`.

#### T-052 — Documentation and task-board closure

- **Status:** `TODO` (Manager-owned)
- **Objective:** Reconcile docs, contracts, decisions, and task statuses after release readiness.
- **Requirements:** NFR-DEV-005
- **Dependencies:** T-051
- **Scope:** Update README status, NOTES statuses, DECISIONS final states, review log, runbook links;
  archive reports.
- **Allowed paths:** `README.md`, `NOTES.md`, `DECISIONS.md`, `REVIEW.md`, `AGENTS.md` (Manager only)
- **Out of scope:** Code changes.
- **Acceptance criteria:** No stale status; all decisions recorded; all verified tasks justified; no
  unverified task marked VERIFIED.
- **Required tests:** Link check; status consistency; traceability check.
- **Privacy/security:** No secrets in docs.
- **Performance:** N/A.
- **Deliverables:** Updated planning docs.

---

### Phase 6 — Deferred Phase 2/3 (not authorized)

#### T-053 — OAuth design spike and security review

- **Status:** `BLOCKED` (T-051, D-020, OQ-007)
- **Objective:** Design Gmail OAuth without ApplySmart accounts, with minimal scopes and no server
  refresh-token persistence.
- **Requirements:** FR-PH2-001, NFR-PRIV-009, NFR-SEC-011
- **Dependencies:** T-051; owner approval of OQ-007
- **Scope:** PKCE flow; token storage in encrypted vault; per-request access token; payload-bound send
  approval; revocation; threat-model additions; no code.
- **Allowed paths:** `reports/implementation/T-053.md`
- **Out of scope:** Implementation, Gmail API calls, background scanning.
- **Acceptance criteria:** Design covers scopes, consent, token lifecycle, CSRF/state, revocation,
  approval, failure modes; security/privacy review signs off.
- **Required tests:** Design checklist; threat-model update; no code.
- **Privacy/security:** No server refresh tokens; minimal scopes.
- **Performance:** N/A.
- **Deliverables:** Design report.

#### T-054 — Gmail authorization and send-with-approval

- **Status:** `BLOCKED` (T-053)
- **Objective:** Implement OAuth connect/disconnect and one explicitly approved send.
- **Requirements:** FR-PH2-001
- **Dependencies:** T-053
- **Scope:** PKCE, token vault, per-request access, approval UI, send adapter, tests.
- **Allowed paths:** `apps/web/src/features/email/**`, `packages/encryption/**`,
  `services/ai/**` (only if approved), tests
- **Out of scope:** Mailbox scanning, automated follow-ups, bulk send.
- **Acceptance criteria:** Minimal scopes; no server token persistence; approval bound to payload;
  replay rejected; revocation works.
- **Required tests:** OAuth state/PKCE; token storage; approval/replay; send failure; revoke.
- **Privacy/security:** High-risk; separate review.
- **Performance:** No claim.
- **Deliverables:** Integration, tests.

#### T-055 — Application tracker and email status

- **Status:** `BLOCKED` (T-053)
- **Objective:** Track applications in the encrypted vault; optionally derive status from approved
  email metadata.
- **Requirements:** FR-PH2-002
- **Dependencies:** T-053
- **Scope:** Vault-backed application records; manual status; optional email parsing with approval.
- **Allowed paths:** `apps/web/src/features/tracker/**`, `packages/encryption/**`, tests
- **Out of scope:** Server-side tracking database, background mailbox access.
- **Acceptance criteria:** Works manually without email; encrypted at rest; deletion; no server
  persistence.
- **Required tests:** CRUD; encryption; deletion; no-network email mode.
- **Privacy/security:** Vault-first.
- **Performance:** No claim.
- **Deliverables:** Tracker, tests.

#### T-056 — GitHub analyzer bounded agent

- **Status:** `BLOCKED` (T-051, OQ-008)
- **Objective:** Analyze public GitHub projects with a bounded, allowlisted tool-calling agent.
- **Requirements:** FR-PH2-003, NFR-SEC-010
- **Dependencies:** T-051; owner approval
- **Scope:** GitHub API adapter; SSRF/redirect protection; rate limits; step/call limits; repo-content
  prompt-injection defenses; tests.
- **Allowed paths:** `services/ai/src/tools/**`, `services/ai/src/graphs/**`, tests
- **Out of scope:** Private repos, write actions, code execution.
- **Acceptance criteria:** No arbitrary URLs; private IP blocked; redirects checked; bounded calls;
  repo content treated as data.
- **Required tests:** SSRF corpus; redirect; rate limit; injection; call cap.
- **Privacy/security:** Egress allowlist; no credentials in prompts.
- **Performance:** No claim; measure.
- **Deliverables:** Bounded analyzer, tests.

#### T-057 — Conversational career assistant orchestrator

- **Status:** `BLOCKED` (T-051)
- **Objective:** Orchestrate reusable, bounded subgraphs for career Q&A without unbounded autonomy.
- **Requirements:** FR-PH2-004
- **Dependencies:** T-051
- **Scope:** Router; reusable subgraphs; context limits; tool allowlist; human approval; tests.
- **Allowed paths:** `services/ai/src/graphs/**`, `apps/web/src/features/assistant/**`, tests
- **Out of scope:** Unbounded agents, external actions without approval, persistent chat history.
- **Acceptance criteria:** Bounded steps/calls; no cross-session context; no unauthorized actions;
  evidence-backed answers.
- **Required tests:** Routing; limits; injection; cross-session; approval.
- **Privacy/security:** Ephemeral state; no logs.
- **Performance:** No claim; measure.
- **Deliverables:** Orchestrator, tests.

---

## 3. Task template (for future tasks)

```markdown
#### T-xxx — Title

- **Status:** TODO | READY | BLOCKED
- **Type:** AI | Non-AI
- **Objective:** One sentence.
- **Requirements:** IDs
- **Dependencies:** Task IDs or "none"
- **Scope:** Exact work.
- **Allowed paths:** Exact globs.
- **Out of scope:** Explicit exclusions.
- **Evaluation gate (AI tasks):** component suite, workflow suite, E2E suite, baseline, thresholds,
  token/latency budgets, regression tolerance, real-model evidence required
- **Acceptance criteria:** Numbered, testable.
- **Required tests:** Exact commands/scenarios, split into fast deterministic and real-model.
- **Privacy/security:** Data handled, storage, cleanup, threats.
- **Performance:** Targets/measurements or "N/A".
- **Deliverables:** Files and report.
```

A task is **ready** only when:

1. Dependencies are `VERIFIED`.
2. Required decisions are `Accepted`.
3. Allowed paths are unambiguous.
4. Acceptance criteria and tests are runnable in the environment.
5. No open question blocks the implementation.
6. For AI tasks: the component, workflow, and end-to-end evaluation gate, baseline, thresholds,
   token/latency budgets, and regression tolerance are defined in `EVALS.md` and this board.

A task is **done** only under `AGENTS.md` §10 and after independent review. An AI task is never done
on mock-only evidence.

---

## 4. Review and status rules

- Coder writes `reports/implementation/T-xxx.md`; does not edit this board.
- Tester writes `reports/reviews/T-xxx-review.md`; does not edit production code.
- Manager updates status and records the verdict in `REVIEW.md`.
- `VERIFIED` requires: all acceptance criteria, required tests, no P0/P1 findings, no unexplained
  deviations, mandatory evaluation layers passing, real-model evidence for AI tasks, and Manager
  acceptance.
- Mandatory evaluation failure or `NOT RUN` is a FAIL/BLOCKED verdict. Mock-only evidence never
  verifies an AI task.
- Threshold or expected-result changes without an approved decision are a blocking finding.
- Dataset leakage, held-out tuning, or a misleading benchmark claim is a blocking finding.
- A fix task is a new task; do not reopen a verified task silently.
- A task that changes scope, contracts, retention, crypto, or network boundaries requires a new
  decision and review.

---

## 5. Planning limitations

1. The repository contained only `README.md` at planning time. No code, dependencies, CI, or
   infrastructure existed to inspect.
2. Git is not initialized. No history, branches, or diffs are available.
3. External projects were not audited. `job-apply-t3` is unavailable (HTTP 404); `pdf-service` and
   `gap-finder` expose no detected license. No reuse is authorized.
4. No target hardware, model, or engine was available. All performance/accuracy figures remain
   hypotheses.
5. No legal review was performed. Retention, jurisdiction, cookies, and OAuth require owner/legal
   decisions.
6. Task estimates are not time estimates. Each task is scoped to one coding session, but session
   length is not guaranteed.
7. No evaluation baseline exists. Every threshold in `EVALS.md` is a proposal until approved and
   calibrated against a first run; none is presented as achieved.
8. No judge model, annotation capacity, or evaluation hardware is confirmed. T-013E, T-017, and
   T-048 therefore carry external blockers.
