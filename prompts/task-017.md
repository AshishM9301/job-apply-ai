# T-017 — Initial local inference benchmark, baselines, and A–E ablation input

**Status:** `READY`
**Type:** AI evaluation infrastructure / real-model benchmark (containerized runner + native Ollama)
**Dependencies:** T-015, T-016, T-013A, T-013C, T-014A (all `VERIFIED`); T-014/T-013B/T-013D foundations
**Decisions:** D-009, D-022, D-034, D-035, D-037, D-040, **D-043** (local hardware/native Ollama),
**D-044** (real-model baselines before final thresholds), **D-027** (production hosting deferred)
**Requirements:** NFR-PERF-003, NFR-PERF-005, NFR-COST-001, NFR-COST-002, NFR-EVAL-005, NFR-EVAL-007,
NFR-EVAL-008, NFR-EVAL-009, D-009, D-034, D-043, D-044
**Evaluation gate:** Reproducible real-model benchmark/baseline runs on the available local hardware
and model candidate(s), with honest `NOT RUN` for unavailable candidates/engines; deterministic
offline harness/dry-run tests; baseline reports in `reports/benchmarks/`. Final numeric accuracy
thresholds are **not** approved here (`OQ-028` waits for baselines + owner approval).

---

## 1. Read before editing

1. `AGENTS.md` — §3.1 (scope), §3.2 (privacy), §3.3 (security), §3.4 (evidence/accuracy), §3.5
   (Evaluation-Driven Development), §3.8 (tests), §3.9 (documentation ownership: the Coder writes
   approved implementation/evaluation files and `reports/implementation/T-017.md` only; do **not**
   edit `NOTES.md`, `REVIEW.md`, task statuses, or any planning document).
2. This prompt, `EVALS.md` §4–§7 (layers, metadata §5.3, repetitions, proposed thresholds), `SPEC.md`
   NFR-PERF/NFR-COST/NFR-EVAL, `PRIVACY.md` §6.5/§8/§13, `ARCHITECTURE.md` §11/§12/§16.2, `DECISIONS.md`
   D-009/D-034/D-040/D-043/D-044, `NOTES.md` T-017/T-014A.
3. Existing code/fixtures (read-only unless in §4):
   - `services/ai/evals/**` — versioned datasets/cards, deterministic evaluators, fast runner, suites,
     baselines, ablation strategy hooks; `services/ai/src/models/**` providers (mock + Ollama native,
     health/metadata/timings/unload from T-014A); `services/ai/tests/**`.
   - `infrastructure/compose/native-ollama.override.yml` — Mode B overlay for `ai` only
     (`host.docker.internal:11434`); do not create another Ollama container or edit Compose.
   - `infrastructure/README.md` native Ollama runbook; `scripts/dev.ps1` (read-only; no edits unless
     required and authorized — T-017 does not authorize changing it).
   - `reports/benchmarks/**` — existing mock baseline/report layout.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Owner environment and decisions (D-043/D-044)

**Read-only inventory recorded by the Manager on 2026-12-16 (no changes/downloads):**
- Host: Windows 11 Pro (10.0.26300), AMD Ryzen 5 5600X (6 cores / 12 logical), **15.93 GB RAM**,
  **NVIDIA GeForce RTX 3060 12,288 MiB VRAM** (driver 621.47).
- Native Windows Ollama **0.40.21** at `http://127.0.0.1:11434` (`http://host.docker.internal:11434`
  from containers); no Ollama container.
- Installed models observed via read-only `ollama list`/`/api/tags`:
  `qwen2.5:7b` (4.7 GB, digest `845dbda0ea48…`), `qwen3-coder-32k:latest` (18 GB, digest
  `fcacabbfd843…`), `qwen3-coder:30b` (18 GB, digest `06c1097efce0…`).
- **Qwen3 8B is NOT installed.** It is an initial benchmark candidate only if available and
  compatible; **do not download/pull/install it or any model**. `qwen2.5:7b` is an available local
  candidate for the initial baseline. The 18 GB coder models exceed 12 GB VRAM and are not preferred
  initial candidates (on a 16 GB-RAM host they may offload and be slow); running them is optional and
  must not exceed the task's time/budget or replace the baseline candidate. The initial candidate is
  **not** the final production model; final model/artifacts are benchmark-driven (OQ-003/OQ-020 open).
- Re-check read-only at run time: if the owner has manually installed another candidate (e.g., Qwen3
  8B), record its metadata and benchmark it if compatible; otherwise record `NOT RUN` with the reason.
- **Evaluate locally on existing hardware** (D-044); establish real-model baselines **before**
  requesting final numeric accuracy thresholds; synthetic/sanitized/versioned artifacts only; strict
  security/privacy; no weakening of evaluation requirements.
- vLLM is deferred (D-009): record vLLM as `NOT RUN` (deferred), not failed/selected. Production
  hosting/GPU rental/jurisdiction remains deferred (D-027); do not change Compose, firewall, or host
  configuration.

---

## 3. Objective

Produce reproducible initial real-model baseline/benchmark reports on the available local hardware and
native Ollama, covering model/engine metadata, structured-output validity, component metrics from the
existing versioned evaluation suites, latency/token/memory observations, cost assumptions, and an
A–E architecture ablation where feasible — without downloading models, without adding production
features, and without weakening any evaluation or privacy requirement. The reports feed the Manager's
later threshold request (OQ-028) and model-candidate discussion; they are not a final production model
selection.

---

## 4. Allowed files

```text
services/ai/evals/**                 # eval runners/datasets/baselines/reports support if needed (no production src changes)
reports/benchmarks/**                # versioned benchmark reports/raw synthetic artifacts/baselines
reports/implementation/T-017.md      # implementation report (Coder-owned)
scripts/benchmark.*                  # optional benchmark launcher (only if needed; PowerShell-compatible, no network except local Ollama)
```

**Nothing else.** No `services/ai/src/**` production modules, no `services/ai/tests/**` unless a
pure eval test helper is truly required (explain if so; prefer keeping harness tests under evals),
no `apps/web/**`, no `packages/**`, no `docker-compose.yml`/`infrastructure/**`/Dockerfile, no
`package.json`/`pnpm-lock.yaml`/Python manifests or requirements, no planning documents (`NOTES.md`,
`REVIEW.md`, `DECISIONS.md`, `EVALS.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`,
`AGENTS.md`), no Git write.

**Out of scope:** Model download/install/pull/quantization changes; feature prompts/workflows (T-030+);
changing thresholds or expected results; training/fine-tuning; production deployment/Compose changes;
vLLM implementation; real personal data; external APIs/evaluator SaaS/telemetry.

---

## 5. Required work

1. **Read-only environment capture.** Via approved commands (container → native Ollama through Mode B,
   plus host diagnostics already recorded if available): confirm Ollama version, reachable endpoint,
   and `/api/tags` model names/digests/sizes; record hardware/OS details in every report. Do not print
   environment files/secrets; do not pull/download models; do not start a second Ollama; do not
   modify firewall/host config. If native Ollama is unreachable, stop and report the blocker (do not
   claim benchmark results).
2. **Runner readiness.** Use the existing versioned evaluation harness/provider abstractions and
   datasets; verify a deterministic offline dry-run/mock path and harness parity tests still pass.
   Keep real-model execution separate from fast CI. If the existing runner cannot execute the real
   provider without a production-code change, stop and report the precise blocker rather than editing
   production modules here.
3. **Baselines with available model(s).** At minimum run the initial baseline with the
   available local candidate `qwen2.5:7b` on the relevant existing versioned component/evaluation
   datasets (use synthetic/sanitized versioned splits; no tuning on held-out/adversarial data).
   Record:
   - dataset IDs/versions/hashes, prompt/schema versions/hashes, task/evaluator identities;
   - model name, digest, quantization/parameter size, Ollama version, host hardware/OS/VRAM/RAM,
     inference settings (context/output limits, temperature, seed if any, concurrency 1);
   - at least **3 repeated runs** for stochastic/model-dependent metrics; report individual results,
     central tendency, spread/uncertainty, failures/retries; cold-vs-warm state where measurable;
   - library timing fields reported by Ollama (`load_duration`, `prompt_eval_duration`,
     `eval_duration`), tokens/s, input/output tokens, latency (p50/p95/p99 where applicable), model
     calls, retries, memory/GPU observations where actually measured (if host GPU memory is not
     measurable from the container, mark it `NOT RUN`/unavailable, do not invent);
   - structured-output validity/repair metrics and deterministic evaluator metrics from existing
     suites (accuracy/precision/recall/F1 or exact-match as defined by the suite); mark unavailable
     metrics clearly.
   Record Qwen3 8B as `NOT RUN` (not installed; no auto-download) unless the owner installed it; vLLM
   `NOT RUN` (deferred). Other installed models (qwen3-coder-32k/30b) are optional exploratory runs
   only; if not run or too large/slow, record why; never substitute them for the Qwen3 8B candidate.
4. **A–E architecture ablation.** Use the existing strategy harness (A simple prompt, B structured
   prompt, C structured+RAG, D LangGraph+RAG, E LangGraph+RAG+verification per EVALS/D-034) on
   identical held-out data, model/settings/hardware, temperature, max tokens and repetitions where
   feasible for the available model. Report measured benefit/cost for each step or mark specific
   strategies/cells `NOT RUN` with a concrete reason (e.g., feature not implemented yet, call/time
   budget, unavailable model) rather than fabricating comparisons. State whether the evidence
   justifies added complexity; do not assume LangGraph/RAG improves accuracy.
5. **Reports and baselines.** Write reproducible reports under `reports/benchmarks/` (Markdown + JSON
   raw/aggregate, versioned/named, synthetic only) and any updated baseline JSON in the established
   repository format (without overwriting/changing existing mock baselines or thresholds). Include
   methodology, commands, exact environment, all metadata in EVALS §5.3, raw/repeat results,
   uncertainty, failures, cost assumptions (explicit $0/marginal or hourly assumptions), limitations,
   and a clear statement that these are initial local baselines, not final production selections or
   approved thresholds. No prompts/outputs/personal data in logs or reports beyond synthetic,
   labeled failure examples required by EVALS.
6. **Deterministic verification.** Add/update deterministic offline tests for any new eval/runner code
   (parsing, aggregation, metadata/schema validation, failure paths, repeat handling, no network in
   fast tests; synthetic fixtures; no held-out leakage). Run the existing eval suite mounted in the
   AI container plus Ruff/mypy on `evals`. Keep the web/repository gates unchanged.
7. **No final thresholds.** Do not edit `EVALS.md` or proposed thresholds; do not mark tasks
   `VERIFIED`. Summarize in the report the baseline numbers the Manager can use to request owner
   threshold approval under D-044.

---

## 6. Required tests and commands (sequential; no parallel CI/unit runs)

Use the existing documented mounted-source AI container pattern (host Python is never used). The
exact container/run commands must be adapted to the existing repo tooling, record exact commands/exit
codes. Examples of the expected pattern:

```powershell
# Mode B overlay config only (no rebuild of unrelated services; no dashboard/port changes)
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml config --quiet

# Host read-only environment checks (never print secrets/env dumps)
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
ollama --version
ollama list

# AI container: native reachability + model metadata via /api/version and /api/tags (read-only, no pulls)
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml run --rm ai `
  python -c "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/version', timeout=5).status)"
# evaluation runner commands (mounted source) with the selected model/settings; exact command in report
# offline tests (mounted AI test image as in prior eval tasks)
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/pytest -p no:cacheprovider evals/tests
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache evals; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache evals"

# Unchanged repository gates
pnpm --filter @applysmart/web test                         # existing baseline (27 files / 182 tests)
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test                 # 6 files / 54 tests
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1
$new = @(git ls-files --others --exclude-standard | ForEach-Object { (Resolve-Path $_).Path })
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1 @new
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1                 # 54/54
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline
```

- Real-model runs must execute inside the AI container against the native Ollama via the Mode B
  overlay. Do not start duplicate Ollama or containers that remain running; clean up any local
  benchmark containers/networks you create without altering the owner's running Mode A stack. Do not
  edit scripts to strip proxy/firewall checks; no firewall changes.
- Mock/dry-run evaluations are not real-model evidence. A real-model run that cannot execute is
  `NOT RUN` with a reason, never `PASS`.
- If GPU memory or vLLM or Qwen3 8B cannot be measured/run, mark it `NOT RUN` explicitly.
- Record exact commands, exit codes, sample sizes, repetitions, raw result file paths, and actual
  timings/accuracy outcomes. No real prompts/outputs/PII in logs/reports.

---

## 7. Privacy and security requirements

- Synthetic, sanitized, versioned evaluation data only; no real resumes/JDs/PII; no external model
  APIs, telemetry, tracing, or evaluator SaaS; no network beyond local native Ollama on the owner host.
- Never log prompts/model messages/responses/raw content or secrets; inspect inference logs for
  prompt leakage and report only aggregate evidence (use synthetic sentinels).
- No model downloads/installs/pulls; do not alter Ollama configuration/firewall/Compose/ports; do not
  leave extra containers/volumes/networks; never print `.env` or credentials.
- Reports may include aggregate metrics, synthetic canary/sentinel results, and labeled synthetic
  failure examples per EVALS; never real personal data. No external links/tracking.

---

## 8. Acceptance criteria

1. Read-only environment/model inventory verified and recorded (hardware, OS, native Ollama version,
   model names/digests/sizes, availability of Qwen3 8B = not installed → `NOT RUN` unless owner added).
2. Initial real-model baselines executed with at least one available local candidate (`qwen2.5:7b`)
   on existing versioned synthetic/sanitized datasets/suites, ≥3 repetitions for model-dependent
   metrics, with complete metadata (dataset/prompt/schema/model/engine/hardware/settings/date/n/uncertainty).
3. Metrics include structured-output validity, deterministic evaluator results, latency (cold/warm/
   p50/p95/p99 where applicable), tokens/s, token counts, calls/retries, cost assumptions, failures;
   unavailable measurements clearly `NOT RUN` with reasons. No invented metrics/targets.
4. A–E architecture ablation is executed where feasible on identical data/model/settings or each
   missing strategy/cell is explicitly `NOT RUN` with a concrete reason; report states measured
   benefit (or lack) and whether added complexity is justified; does not treat assumptions as results.
5. Reproducible reports under `reports/benchmarks/` (markdown + JSON/raw synthetic artifacts) and
   implementation report include exact commands, exit codes, environment, data/prompt versions,
   results/uncertainty/failures/limitations; existing mock baselines/thresholds unchanged.
6. Offline deterministic tests for new eval/runner code pass inside the AI container (mounted source),
   Ruff/mypy clean, and all §6 repository gates pass; no planning-document edits; only §4 files
   changed; tree and explicit untracked secret scans clean; no Git write; running owner Mode A stack
   untouched/healthy.
7. No final thresholds requested/approved and no `VERIFIED` claim; report provides baseline data for
   the Manager's later OQ-028 threshold request (D-044).

---

## 9. STOP conditions

Stop and report (do not work around) if:

- native Ollama is unreachable or no compatible installed model exists (report blocker; do not
  download/install, do not fabricate results, do not use mock as real-model evidence);
- a benchmark requires changing production code outside §4, a new dependency, manifest/lockfile,
  Compose/Dockerfile, firewall, or host configuration;
- real-model execution would leave the owner's stable stack altered, expose ports, or require
  downloading a model;
- a required deterministic test/evaluation cannot run, or real-model evidence cannot be reproduced;
- a prompt/output/PII leak or secret is encountered (never print it);
- results would require changing datasets, expected outputs, or thresholds to pass (never do);
- the task cannot be completed honestly in one session/time budget (mark partial/NOT RUN sections
  honestly and report exact gaps).

---

## 10. Report format

Write `reports/implementation/T-017.md`:

```markdown
# Implementation Report — T-017

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Environment and inventory
- hardware/OS/VRAM/RAM, native Ollama version, installed models/digests/quantization,
  Qwen3 8B availability and NOT RUN reason, network/topology notes

## Runner and dataset configuration
- eval runner commands, datasets/versions/hashes, prompt/schema versions, settings, mounted-container
  execution, no downloads

## Real-model baseline results
- per dataset/metric table: n, runs, mean/median/spread/uncertainty, structured validity, evaluator
  metrics, failures/retries, tokens/s, latency/timings, memory/GPU observations if measured, cost
  assumptions; NOT RUN cells and reasons

## A–E architecture ablation
- comparable configuration, measured gains/costs per strategy or NOT RUN reasons, recommendation
  (no complexity claim without measurement)

## Files created or modified

## Commands run
- exact commands and exit codes/results (tests, mounted pytest/ruff/mypy, repo gates, benchmark runs)

## Acceptance criteria
- [ ] AC-1 … AC-7 — evidence

## Evaluation gate
- component/workflow/e2e/adversarial/regression results and real-model evidence; AI E2E results from
  existing suites; unavailable cells NOT RUN; no threshold changes

## Privacy and security review
- synthetic-only data, log inspection, no model download, no PII/secrets in reports/logs

## Limitations, risks, and follow-ups
- local hardware/native Ollama constraints, missing Qwen3 8B/vLLM, unmeasured GPU memory/latency,
  candidate not final production model, threshold request pending D-044/OQ-028

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. Independent review and the Manager gate follow; do not edit `NOTES.md`/`REVIEW.md` or mark
statuses. T-024/T-030 and later tasks are not authorized by this prompt.
