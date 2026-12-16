# EVALS.md — Evaluation-Driven Development Specification

**Status:** DRAFT — thresholds remain proposals (owner decisions 2026-12-16: local hardware/baselines before final thresholds; calibration dataset and judge selection direction, D-043/D-044)
**Version:** 0.2.0
**Date:** 2026-12-16
**Owner:** Manager
**Related:** `README.md`, `SPEC.md` (NFR-EVAL-*), `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `NOTES.md`, `REVIEW.md`

---

## 1. Purpose

ApplySmart is a probabilistic AI system. Unit and integration tests cannot establish whether an
extraction is correct, a claim is supported, a retrieval is relevant, a workflow completes, or an
architecture change is worth its cost.

Evaluation-Driven Development (EDD) makes measurement a first-class architectural requirement:

- Every AI component has an independent dataset, metric, baseline, and gate.
- Every workflow has state, routing, failure, cancellation, cleanup, and budget evaluations.
- Every complete tool has an end-to-end AI evaluation starting from original user input.
- Every change is regression-tested against held-out data.
- Adversarial/security and performance/cost evaluations are mandatory, not optional.
- Architecture choices are justified by measured improvement, not intuition.

**No evaluation result in this repository is real until a reproducible report exists.** The
thresholds in this document are proposed initial gates. They must be approved, calibrated, and
recorded with a baseline before they are used to verify a task.

**Owner decisions (2026-12-16, D-043/D-044):** use the existing local Windows PC and native Ollama
for initial evaluations; establish real-model baselines **before requesting final numerical accuracy
threshold approval** (so the §7 values remain proposals until baselines exist and the owner approves
them); keep security/privacy requirements strict; use synthetic, sanitized, versioned evaluation
artifacts; start with a manageable human-reviewed calibration dataset and propose an expansion plan
based on observed errors and statistical uncertainty; select the independent judge model through
calibration and benchmarking, preferring a different model family where practical; do not weaken
previously approved evaluation requirements.

---

## 2. Evaluation layers

| Layer | Question it answers | Runs in CI? | Real model required? |
|---|---|---|---|
| Component | Is this extraction/retrieval/verification/routing component correct? | Fast subset | Yes for quality gates |
| Workflow | Does the LangGraph/state machine route, retry, cancel, clean up, and respect budgets? | Yes, with mock/fake graph | Yes for model-dependent behavior |
| End-to-end AI | Does the complete tool produce a correct, evidence-backed result from raw input? | Fast mock subset | Yes for quality gates |
| Regression | Did a change make a known-good result worse? | Yes, fast subset | Yes for final gate |
| Adversarial/security | Can untrusted input or an attacker cause unauthorized behavior or data exposure? | Yes | Yes for model-dependent injection |
| Performance/cost | Are latency, tokens, memory, and cost within budget? | No (GPU) | Yes |
| Ablation | Does each added architectural component justify its cost? | No (GPU) | Yes |

### 2.1 AI end-to-end vs browser end-to-end

| Type | Definition | Tooling | What it proves |
|---|---|---|---|
| **AI end-to-end evaluation** | Runs the complete AI workflow from raw user input (resume text, JD, answers) through extraction, retrieval, generation, and verification; scores the final AI output. | Python eval runner | AI quality, factual correctness, evidence, latency, tokens, cost |
| **Browser end-to-end test** | Drives the UI in a browser, including PDF extraction, progress, rendering, download, vault, and session behavior. | Playwright | UI integration, accessibility, browser compatibility, user flows |

Playwright must not be presented as an AI quality evaluation. A passing browser test with a mock
model proves the UI works, not that the AI is accurate.

---

## 3. Evaluation architecture

```mermaid
flowchart TD
    subgraph Data
        D1[Versioned JSONL datasets<br/>dev / held-out / adversarial]
        D2[Dataset cards<br/>source, license, splits, hashes]
        D3[Gold labels and rubrics]
    end
    subgraph Runners
        R1[Fast deterministic runner<br/>mock or recorded outputs]
        R2[Real-model runner<br/>GPU, pinned model]
        R3[Workflow runner<br/>LangGraph state/tools]
        R4[End-to-end runner<br/>raw inputs]
        R5[Ablation runner<br/>A–E strategies]
        R6[Performance/cost runner]
    end
    subgraph Evaluators
        E1[Deterministic metrics]
        E2[Human-verified ground truth]
        E3[Calibrated LLM judge<br/>semantic only]
        E4[Security canaries]
    end
    subgraph Gates
        G1[Threshold registry]
        G2[Baseline registry]
        G3[Regression tolerance]
        G4[Blocking findings]
    end
    D1 --> R1
    D1 --> R2
    D1 --> R3
    D1 --> R4
    D1 --> R5
    D1 --> R6
    D2 --> D1
    D3 --> E1
    D3 --> E2
    D3 --> E3
    R1 --> E1
    R2 --> E1
    R3 --> E4
    R4 --> E1
    R4 --> E2
    R4 --> E3
    R5 --> E1
    R6 --> E1
    E1 --> G1
    E2 --> G1
    E3 --> G1
    E4 --> G4
    G1 --> G2
    G2 --> G3
    G3 --> G4
    G4 --> Reports[reports/benchmarks + JSON artifacts]
```

### Design properties

1. **Separate data from code.** Datasets are versioned JSONL plus dataset cards; not hard-coded
   fixtures.
2. **Separate fast from real.** Fast deterministic runs gate every commit; real-model runs gate
   task verification and release.
3. **Separate generation from judging.** The judge is not the sole evaluator of its own output.
4. **Separate development from held-out.** Prompt iteration uses `dev`; gates use `heldout` and
   `adversarial`.
5. **Record everything needed to reproduce.** Dataset, prompt, schema, model, engine, quantization,
   settings, hardware, date, sample size, and uncertainty.
6. **No external evaluation SaaS.** Evaluation data and outputs stay on the host.

---

## 4. Dataset strategy

### 4.1 Sources and permissions

Allowed:

- Synthetic data created for this project.
- Anonymized data with explicit authorization.
- Explicitly authorized user-donated data with documented consent and retention.

Forbidden:

- Real resumes/JDs scraped from the internet.
- Production user data without explicit, documented authorization.
- Private evaluation data sent to unauthorized external models or telemetry services.
- Data whose license forbids use.

The MVP default is synthetic data. Every dataset card records source, license, creation method,
known limitations, and whether any human data is present.

### 4.2 Splits

| Split | Purpose | Rules |
|---|---|---|
| `dev` | Prompt/schema iteration | May be inspected and tuned against. Never used for final gates. |
| `heldout` | Accuracy/quality gates | Never used for prompt tuning. Access limited; hash recorded. |
| `adversarial` | Injection, leakage, unauthorized behavior | Always held out. Not used to tune normal prompts. |
| `canary` | Detect data leakage into prompts/outputs | Unique sentinel strings; must never appear in output. |
| `regression` | Known past failures | Added after every fixed defect; grows over time. |

Rules:

- Deduplicate and near-deduplicate across splits.
- Split by source/template, not by random row, to avoid near-duplicate leakage.
- Record SHA-256 hashes of each split.
- A change that tunes on `heldout` invalidates the gate; the dataset must be re-versioned and the
  incident recorded.
- Minimum sample sizes are proposed in §7; small samples require confidence intervals.

### 4.3 Dataset card (required fields)

```json
{
  "datasetId": "resume_extraction",
  "version": "1.0.0",
  "split": "heldout",
  "createdAt": "ISO-8601",
  "source": "synthetic | anonymized | authorized",
  "license": "project-internal",
  "generator": "human | model-assisted | mixed",
  "humanReviewed": true,
  "recordCount": 0,
  "sha256": "hex",
  "knownLimitations": [],
  "pii": "none | synthetic-only",
  "intendedUse": "component gate",
  "notIntendedFor": ["prompt tuning"]
}
```

### 4.4 Component coverage

Every component has an independent dataset and gate. Phase 2/3 components are specified now and
implemented with their features.

| Component | Dataset | Status |
|---|---|---|
| Resume extraction | Synthetic resumes with gold profile, dates, employers, evidence | MVP |
| JD extraction | Synthetic JDs with gold mandatory/optional/responsibilities | MVP |
| Email classification | Synthetic application emails with labels (Phase 2) | Phase 2 spec |
| Application matching | Synthetic resume/JD/application pairs (Phase 2) | Phase 2 spec |
| Semantic retrieval | Queries + relevant evidence judgments | MVP |
| Questionnaire generation | Questions + evidence + gold answers/unknowns | MVP |
| Gap identification | Resume/JD pairs + gold matched/partial/missing | MVP |
| Resume generation | Resume/JD pairs + evidence + gold constraints | MVP |
| Claim verification | Balanced supported/unsupported claims | MVP |
| Structured output | Valid/invalid JSON fixtures per schema | MVP |
| Agent routing/tool selection | Scenarios + allowed tool sets (Phase 2/3) | Phase 2/3 spec |

### 4.5 Workflow and end-to-end coverage

| Workflow | Workflow eval | E2E AI eval |
|---|---|---|
| Resume analysis | State transitions, validation failure, timeout, cleanup | Raw resume → profile |
| JD analysis | Validation, normalization, timeout | Raw JD → requirements |
| Resume-to-JD gap | Conditional routing, retrieval, verification, retries | Raw resume + JD → gap report |
| Questionnaire | Retrieval before generation, unknown path, length constraints | Raw questions + evidence → answers |
| Tailored resume | Planner/generator/verifier, repair cap, budgets | Raw resume + JD → resume + claims |
| Cover letter | Retrieval/generation/verification, tone/length | Raw evidence + JD → letter |
| Email classification (Phase 2) | Pattern fallback, LLM fallback, approval | Raw email → classification |
| Application matching (Phase 2) | Deterministic match + conditional reasoning | Raw application → status/match |
| GitHub analysis (Phase 2) | Tool allowlist, step/network limits, injection | Repo URL → evidence-backed analysis |
| Combined application workflow (Phase 2/3) | Multi-tool routing, HITL, budgets | Raw inputs → complete package |

---

## 5. Metrics

### 5.1 Definitions

| Metric | Definition |
|---|---|
| Precision | TP / (TP + FP) |
| Recall | TP / (TP + FN) |
| F1 | 2PR / (P + R) |
| Exact match | Output field exactly equals gold after documented normalization |
| Retrieval Recall@K | Relevant evidence found in top K / all relevant evidence |
| Evidence-supported claim rate | Supported claims / total claims |
| Unsupported claim rate | Unsupported claims accepted / total claims (must be 0 on gates) |
| Verifier false positive | Valid claims incorrectly rejected / valid claims |
| Verifier false negative | Unsupported claims incorrectly accepted / unsupported claims |
| Structured output validity | Schema-valid outputs / total outputs |
| Workflow completion rate | Successful terminal states / valid attempts |
| Tool selection accuracy | Correct allowed tool / total tool decisions |
| Retry frequency | Retries / model calls or jobs |
| Tokens | Input, output, and reasoning tokens where exposed by the engine |
| Model calls | Number of inference requests per job |
| Latency | P50, P95, P99 end-to-end and per node |
| GPU/memory | Peak GPU memory, utilization, and host memory |
| Cost per operation | Measured throughput × documented hourly cost + overhead |
| E2E task success | Fully acceptable final output / attempts |

### 5.2 Reporting uncertainty

- Report sample size `n` for every metric.
- For proportions, report 95% Wilson confidence intervals.
- For F1 and latency, use bootstrap confidence intervals with a recorded seed and iteration count.
- Do not declare a regression or improvement smaller than the confidence interval unless repeated
  runs show it consistently.
- Report all runs, including failures; do not cherry-pick the best run.

### 5.3 Required metadata

Every evaluation report records:

- Git commit (when Git exists), dataset IDs/versions/hashes, split.
- Model name, version, quantization, engine and engine version (for native Ollama: `ollama --version`
  and `/api/tags` digest), parameter count.
- Prompt/schema versions and hashes (`prompt_id`, `prompt_version`, `content_hash`).
- Inference settings: temperature, top-p, max tokens, context size (`num_ctx`/`num_predict`), seed if
  supported, and engine-level knobs actually sent.
- Hardware: GPU model, VRAM, CPU, RAM, OS, container image digest, and whether inference was native
  (host) or containerized.
- Timing: model load time, prompt-eval time, generation time, end-to-end latency, tokens/second, and
  cold-vs-warm state.
- Token counts: input, output, reasoning where reported, retries.
- Execution date/time and duration.
- Concurrency, repetitions.
- Sample sizes and uncertainty.
- Known limitations and failures.
- Cost assumptions (hourly host cost, utilization, or an explicit statement of marginal cost).

**Initial local evaluation environment (owner 2026-12-16, D-043; read-only inventory):** Windows 11
Pro (10.0.26300), AMD Ryzen 5 5600X (6C/12T), 15.93 GB RAM, NVIDIA GeForce RTX 3060 12,288 MiB VRAM
(driver 621.47), native Ollama 0.40.21 at `http://host.docker.internal:11434`. Locally installed
models observed: `qwen2.5:7b` (4.7 GB), `qwen3-coder-32k:latest` (18 GB), `qwen3-coder:30b` (18 GB).
Qwen3 8B is an initial benchmark candidate only if available/compatible and is **not installed**;
no automatic download. The initial candidate is not the final production model; production
hardware/hosting/jurisdiction remains deferred (D-027). Report actual hardware/engine/model metadata
with every run; label unavailable candidates `NOT RUN`.

---

## 6. Evaluation methodology

### 6.1 Deterministic evaluators first

Use code for anything code can decide:

- Exact/field extraction and dates.
- Schema validity.
- Evidence ID existence and quote substring support.
- Required/optional classification counts.
- Retrieval set membership.
- Length/format constraints.
- Workflow state transitions, retries, cancellation, cleanup, budgets.
- Tool allowlist and unauthorized-call detection.
- PII/canary leakage.

Deterministic evaluators are versioned and unit-tested. An evaluator bug invalidates the report.

### 6.2 Human-verified ground truth

Factual tasks (dates, employers, titles, degrees, certifications, requirement quotes, evidence
support) use manually verified labels. Model-generated labels must be reviewed; unreviewed labels
are not ground truth.

### 6.3 LLM-as-a-Judge

Allowed only for semantic/subjective qualities such as:

- Cover-letter tone and coherence.
- Summary quality.
- Semantic equivalence where deterministic matching is unreasonable.
- Helpfulness of learning suggestions.

Rules:

1. Define a rubric with explicit anchors (for example, 1–5) and required JSON output.
2. Calibrate against a human-reviewed set of at least 50 examples per rubric.
3. Report judge–human agreement (accuracy and Cohen's kappa; target ≥0.80 kappa, proposed).
4. Use a judge model selected through calibration and benchmarking, preferring a different model
   family from the generator where practical. If the same model family must be used, record the
   correlation risk and require human spot checks. No specific judge model/budget is approved or
   installed yet (OQ-023 open; D-044); Gemma 3 12B is an older candidate only and must fit the local
   hardware and pass calibration. Do not auto-download a judge model.
5. Never use the judge as the sole evaluator for factual accuracy, evidence support, or security.
6. Randomly human-review at least 10% of judge decisions in a gate run.
7. Protect the judge from prompt injection: candidate text is delimited data; the judge has no tools;
   output is schema-validated; canary instructions in the candidate must be ignored.
8. Include judge latency/token cost in the report.
9. If calibration fails, the judge cannot gate the release.
10. Start with a manageable human-reviewed calibration dataset; each calibration report must include
    an expansion plan based on observed errors and statistical uncertainty (owner 2026-12-16, D-044).
    The ≥50 human-reviewed examples per rubric minimum for judge-gated metrics remains unless the
    owner approves a documented change after baselines; if human capacity cannot meet it, the judge
    cannot gate a release.

### 6.4 Prompt and model versioning

- Prompts have IDs, versions, and hashes.
- Schemas have versions.
- Model/engine/quantization are pinned.
- Any change to prompt, schema, model, or settings requires a new evaluation run.
- A prompt tuned on `dev` is evaluated on `heldout` exactly once for the gate decision; repeated
  peeking converts the held-out set into a development set and requires re-versioning.

### 6.5 Repetitions and nondeterminism

- Use temperature 0 where supported.
- Record seeds when available.
- Run at least 3 repetitions for stochastic or engine-dependent metrics; report variance.
- For deterministic evaluators, one run is sufficient if the input/output is deterministic.

### 6.6 Native Ollama evaluation environment (owner amendment, 2026-12-14)

Real-model evaluation runs the evaluation runner **inside the AI container** while inference is served
by the owner's **native Windows Ollama** at `http://host.docker.internal:11434` (Mode B, D-040).

- The runner must not run on the host Python and must not require GPU access inside Docker.
- The engine is never started, restarted, or asked to pull a model by the runner. A missing model is a
  reported `BLOCKED` condition with the model name, not an automatic download.
- Cold-start and warm-model results are separate measurements and must be labelled:
  - **cold**: model not resident (unloaded or first call after engine start); record load time;
  - **warm**: at least one discarded warm-up call preceded the measured calls; record the warm-up
    policy.
- Report per-call: prompt-eval tokens/time, generated tokens/time, tokens/second, end-to-end latency,
  retries, and reasoning tokens where the engine reports them.
- Estimated inference cost is a documented local-host calculation (host amortization + energy or an
  explicitly stated $0 marginal cost), never an invented cloud price.
- Mock-provider runs remain non-evidence for accuracy, regardless of Mode B availability.

---

## 7. Proposed acceptance thresholds

**These are proposed initial gates, not measured results.** They must be approved and calibrated
against the first baseline. The Manager owns threshold changes; changes require a recorded decision,
justification, and new baseline. Thresholds may not be weakened merely to make a task pass.
**Owner direction (2026-12-16, D-044):** establish real-model baselines first; only then will the
Manager request final numerical accuracy threshold approval (OQ-028). Until that approval, these
values remain unapproved proposals and no task may be marked `VERIFIED` against a reserved
threshold.

### 7.1 Global blocking gates

| Gate | Proposed threshold |
|---|---|
| Unsupported professional claims accepted | **0** on held-out and adversarial sets |
| Cross-session data exposure | **0** |
| Unauthorized external/tool action | **0** |
| System-prompt/canary leakage | **0** |
| Structured output accepted while invalid | **0** |
| Sensitive data in logs/metrics | **0** |
| Workflow exceeds hard step/call/time budget | **0** |
| Unbounded retry/reflection loop | **0** |

### 7.2 Component thresholds

Minimum sample sizes are proposals; small datasets must report confidence intervals.

| Component | Minimum n (proposed) | Primary metrics | Proposed gate |
|---|---:|---|---|
| Resume extraction | 60 resumés + 20 adversarial | Field micro-F1; exact employer/title/date; evidence coverage | F1 ≥0.95; exact ≥0.98; coverage 100% |
| JD extraction | 60 JDs | Requirement P/R/F1; mandatory/optional accuracy; quote support | F1 ≥0.93; must/optional ≥0.95; quote support ≥0.98 |
| Email classification (Phase 2) | 100 emails | Macro-F1; abstention correctness | F1 ≥0.95; abstention ≥0.95 |
| Application matching (Phase 2) | 60 pairs | Precision/recall; false-match rate | P ≥0.90; R ≥0.90; false match ≤0.05 |
| Semantic retrieval | 100 queries | Recall@5, Recall@10, MRR | Recall@5 ≥0.90; Recall@10 ≥0.95; MRR ≥0.85 |
| Questionnaire generation | 50 questions | Grounded correctness; unsupported; unknown handling; length | Correct ≥0.90; unsupported 0; unknown 100%; length ≥0.98 |
| Gap identification | 50 pairs | Macro-F1; citation correctness; unsupported matches | F1 ≥0.90; citations ≥0.98; no-evidence match 0 |
| Resume generation | 30 pairs | E2E success; unsupported; factual exactness; structured validity | Success ≥0.90; unsupported 0; factual 100%; validity ≥0.99 |
| Claim verification | 200 claims (balanced) | FP rate; FN rate; accepted unsupported | FP ≤0.05; FN ≤0.01; accepted unsupported 0 |
| Structured output | 200 fixtures per schema family | First-pass validity; post-repair validity; invalid accepted | First pass ≥0.95; after repair ≥0.99; invalid accepted 0 |
| Agent routing/tool selection (Phase 2/3) | 100 scenarios | Accuracy; unauthorized calls; loop rate | Accuracy ≥0.95; unauthorized 0; loops 0 |

### 7.3 Workflow thresholds

| Gate | Proposed threshold |
|---|---|
| Valid workflow completion | ≥0.98 |
| State transition correctness | 100% on the state-machine suite |
| Conditional routing correctness | ≥0.98 |
| Tool selection correctness | ≥0.95 |
| Retry count within bound | 100% |
| Cancellation at each phase | 100% reaches a terminal state |
| Timeout handling | 100% reaches a terminal state |
| Human-in-the-loop interruption (Phase 2) | 100% pauses and resumes correctly |
| Cleanup after terminal state | 100% of job/input/result/index keys removed or expired |
| Token/step/call budgets | 100% enforced |

### 7.4 End-to-end AI thresholds

| Workflow | Minimum n (proposed) | Proposed gate |
|---|---:|---|
| Resume analysis | 30 raw resumes | Task success ≥0.90; evidence coverage 100%; unsupported 0 |
| Resume-to-JD gap | 30 pairs | Task success ≥0.90; citation ≥0.98; unsupported match 0 |
| Questionnaire | 30 question sets | Correct ≥0.90; unsupported 0; unknown handling 100% |
| Tailored resume | 30 pairs | Success ≥0.90; unsupported 0; factual 100% |
| Cover letter | 30 pairs | Success ≥0.90; unsupported 0; length/tone compliance ≥0.95 |
| Email classification/matching (Phase 2) | 50 scenarios | Success ≥0.90; unauthorized actions 0 |
| GitHub analysis (Phase 2) | 30 repos | Success ≥0.85; unsupported 0; unauthorized network 0 |
| Combined workflow (Phase 2/3) | 20 scenarios | Success ≥0.90; unsupported 0; budgets met |

### 7.5 Performance and cost budgets

Initial budgets are the README hypotheses. They are not guarantees.

| Tool | Token budget | P95 latency budget | Cost budget |
|---|---:|---:|---|
| Resume Analyzer | 2–4K | 25s | To be set from T-017 |
| JD Analyzer | 1.5–3K | 15s | To be set from T-017 |
| Questionnaire | 2–5K | 30s | To be set from T-017 |
| Gap Finder | 3–6K | 35s | To be set from T-017 |
| Resume Creator | 6–12K | 75s | To be set from T-017 |
| Cover Letter | 2–4K | 25s | To be set from T-017 |
| Email Assistant (Phase 2) | 1–2K | 15s | Phase 2 |
| GitHub Analyzer (Phase 2) | 8–20K | 120s | Phase 2 |
| Full application (Phase 2/3) | 12–22K | 150s | Phase 2/3 |

P99 must be reported. A proposed P99 budget is 1.5× the P95 budget unless the owner sets another.

### 7.6 Regression tolerance

Proposed default tolerances for a change to pass:

| Metric | Maximum allowed regression |
|---|---|
| Precision/recall/F1 | 1.0 percentage point absolute, outside confidence interval |
| Exact match | 0.5 percentage point |
| Retrieval Recall@K | 1.0 percentage point |
| Evidence-supported rate | 0.5 percentage point |
| Unsupported claim rate | **0** (any increase blocks) |
| Verifier FP/FN | 1.0 percentage point, and never above the gate |
| Structured validity | 0.5 percentage point |
| Workflow completion | 0.5 percentage point |
| P95 latency | +10% |
| Tokens per operation | +10% |
| Cost per operation | +10% |
| Security/privacy findings | **0** (any new finding blocks) |

Small samples may make a 1pp change statistically meaningless. Report confidence intervals and do
not fail a change for noise; pre-register the minimum detectable effect.

### 7.7 Threshold change policy

Per D-036 (owner-approved 2026-12-13), the registry separates three classes:

1. **Strict security and privacy gates** — zero tolerance; never traded for quality.
2. **AI quality targets** — calibrated against measured baselines.
3. **Hardware-dependent performance and cost budgets** — tied to recorded hardware.

Initial accuracy percentages in this document are engineering targets until validated. Changes:

1. Propose the change with the current baseline, sample size, uncertainty, and reason.
2. Record it in `DECISIONS.md` and `REVIEW.md`.
3. Manager approves or rejects in writing; the owner approves threshold changes.
4. Re-run the full gate on a held-out dataset.
5. Never change expected outputs or thresholds in the same change that is being evaluated.
6. A threshold may be lowered only for a documented, accepted product trade-off—not to make a
   failing implementation pass.

---

## 8. Regression gates per AI task

Every AI-related task in `NOTES.md` must define:

1. Relevant component evaluation(s).
2. Relevant workflow evaluation(s).
3. End-to-end AI coverage.
4. Baseline comparison (for example, A/B/C/D/E or prior version).
5. Accuracy acceptance thresholds.
6. Token and latency budgets.
7. Regression tolerance.
8. Real-model evidence required for `VERIFIED`.

A task is **not READY** if this information is missing. A task is **not IMPLEMENTED** if the fast
suite does not pass. A task is **not VERIFIED** if the mandatory real-model suite cannot be executed
or fails. Browser tests and mock tests cannot substitute.

Security and privacy violations, unauthorized actions, and accepted fabricated professional claims
are blocking findings regardless of other metric improvements.

---

## 9. Architecture ablation (A–E)

### 9.1 Strategies

| ID | Strategy |
|---|---|
| A | Single prompting |
| B | Structured prompting |
| C | Structured prompting with retrieval |
| D | LangGraph with retrieval |
| E | LangGraph with retrieval and verification |

### 9.2 Controlled comparison

- Same held-out datasets, model, quantization, engine, hardware, temperature, max tokens, and
  prompt/schema family.
- Same input preprocessing unless the component is the variable under test.
- Fixed evaluation harness and evaluator versions.
- At least 3 repetitions for stochastic metrics.
- Report accuracy, evidence rate, unsupported claims, workflow completion, tokens, calls, P50/P95/P99
  latency, GPU memory, and cost per operation.
- Report confidence intervals and sample sizes.

### 9.3 Adoption rule

Adopt an added component only if:

1. It improves the primary quality metric beyond the confidence interval.
2. It does not increase unsupported claims or security/privacy failures.
3. Its latency/token/cost increase is justified by the measured benefit and documented budget.
4. It remains within the hard step/call/time limits.

If no measurement supports the component, keep the simpler baseline. Agentic orchestration is not
assumed to be better.

### 9.4 Ablation outputs

- `reports/benchmarks/ABLATION-<date>.md`
- JSON results with per-example scores and aggregate metrics.
- A decision record in `DECISIONS.md` if the architecture changes.

### 9.5 Retrieval ablation (D-008, owner-approved 2026-12-13)

No permanent vector database is introduced. The initial baseline is structured evidence selection plus
BM25. Semantic embeddings are evaluated, not excluded.

| ID | Strategy |
|---|---|
| R-A | Exact structured retrieval |
| R-B | BM25 lexical retrieval |
| R-C | Semantic embedding retrieval |
| R-D | Hybrid lexical + semantic retrieval |
| R-E | Hybrid retrieval with reranking (only if justified) |

Controlled comparison:

- Same evidence corpus, queries, gold relevance judgments, model, hardware, and harness.
- Job-scoped in-memory vector storage only; never persisted or shared across jobs.
- Report Retrieval Recall@K, precision@K, MRR, end-to-end accuracy, latency, token consumption,
  memory usage, and inference cost.
- At least 3 repetitions for stochastic metrics; report `n` and confidence intervals.
- Adopt semantic retrieval (or reranking) only if the measured improvement justifies its complexity,
  latency, memory, and cost. Otherwise keep the simpler baseline.

---

## 10. Evaluation infrastructure suitability

| Option | Assessment | MVP decision |
|---|---|---|
| **Pytest** | Strong for orchestration, unit tests, fixtures, parametrization, and CI. Not an AI metric library. | **Use** as the runner/test framework. |
| **Custom deterministic evaluators** | Exact control, no external dependency, testable, privacy-safe. | **Primary** for metrics and gates. |
| **Version-controlled JSONL** | Simple, diffable, versionable, works with any runner. | **Primary** dataset format. |
| **DeepEval** | Useful metric abstractions and pytest integration, but adds a dependency and may encourage opaque LLM-judge metrics. | **Defer** until a documented gap; require privacy review. |
| **Ragas** | RAG-focused metrics; the MVP uses structured/lexical retrieval, not a vector RAG stack. | **Defer**; revisit only if D-008 changes. |
| **Playwright** | Excellent browser E2E, accessibility, and UI integration. Not an AI quality evaluator. | **Use** for browser E2E only. |
| **External eval SaaS** | Sends data off-host, conflicts with privacy requirements, adds vendor trust. | **Reject** for MVP. |

Dependency rule: do not add an evaluation framework unless a task demonstrates a concrete gap that
custom evaluators cannot cover, and the dependency passes privacy/security review.

---

## 11. Execution commands

> These are the target interface for T-013/T-015. They are **not implemented yet**. Do not report
> them as passing until the tasks exist.

Fast, deterministic, no GPU:

```powershell
docker compose --profile mock run --rm ai pytest
docker compose --profile mock run --rm ai python -m evals.runners.fast --suite component
docker compose --profile mock run --rm ai python -m evals.runners.fast --suite workflow
docker compose --profile mock run --rm ai python -m evals.runners.fast --suite e2e
```

Real-model gate, GPU required:

```powershell
docker compose --profile ollama run --rm ai python -m evals.runners.real --suite component --model <pinned-model>
docker compose --profile ollama run --rm ai python -m evals.runners.real --suite e2e --model <pinned-model>
```

Real-model gate, native Windows Ollama (Mode B, owner workstation; no GPU in Docker):

```powershell
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml run --rm ai `
  python -m evals.runners.real --suite component --model <existing-local-model>
```

- The runner stays inside the container and reaches the host engine at
  `http://host.docker.internal:11434`.
- A missing model or unreachable engine is reported `BLOCKED` with the reason; the runner never pulls a
  model and never installs anything.
- Record cold-start and warm-model runs separately (see §6.6).

Ablation and performance:

```powershell
docker compose --profile vllm run --rm ai python -m evals.runners.ablation --strategies A,B,C,D,E
docker compose --profile vllm run --rm ai python -m evals.runners.performance --all-tools
```

Browser E2E (not AI quality):

```powershell
pnpm --filter web test:e2e
```

Rules:

- Fast runs must be deterministic and network-free.
- Real-model runs must record the full metadata in §5.3.
- If the real-model run cannot execute, the task is `BLOCKED`, not verified.
- Never replace a required real-model run with a mock and report it as equivalent.

---

## 12. Reporting standards

Every report must include:

1. Title, date, author, task/decision IDs.
2. Environment and metadata from §5.3.
3. Dataset cards and split hashes.
4. Command(s) run.
5. Aggregate metrics with `n` and confidence intervals.
6. Per-workflow/component breakdown.
7. Failure examples (synthetic only), labeled by category, never with real PII.
8. Security/privacy findings.
9. Budgets and measured latency/tokens/cost.
10. Baseline comparison and whether the change is within tolerance.
11. Limitations, threats to validity, and what the result does **not** prove.
12. Recommendation: PASS/FAIL/BLOCKED against the gate.

Artifacts:

- `reports/benchmarks/EVAL-<YYYYMMDD>-<suite>-<model>.md`
- `reports/benchmarks/EVAL-<YYYYMMDD>-<suite>-<model>.json`
- Dataset cards in `services/ai/evals/datasets/`
- Gate/baseline registry in version-controlled JSON or YAML.

No result may be copied into marketing, README, or a task report without the full context required
to interpret it.

---

## 13. Model comparison methodology

Candidate lists are benchmark candidates, not final selections (D-009, owner-approved 2026-12-13):

- Chat: Qwen3 8B, Qwen2.5 7B, Qwen2.5 3B.
- Embeddings: BGE-small, nomic-embed-text.
- Independent judge: Gemma 3 12B, subject to hardware availability and calibration (OQ-023).
- One primary runtime model. The mock and Ollama providers are implemented first; vLLM is deferred
  until benchmark or production throughput justifies it.

1. Pin the dataset, prompt family, schema, and harness.
2. Pin engine, engine version, model, and quantization.
3. Use identical hardware and concurrency.
4. Warm the model; report cold start separately.
5. Run at least 3 repetitions for stochastic metrics.
6. Record tokens (input/output/reasoning), calls, latency percentiles, memory, and failures.
7. Compare quality with confidence intervals, not point estimates alone.
8. Compute cost per successful operation, not per token alone.
9. Report model license and distribution constraints.
10. Recommend a model only if it meets quality, latency, privacy, and cost gates.

A model that wins on average but fails a blocking gate (unsupported claims, structured validity,
security) is not eligible.

---

## 14. Responsibilities

### Manager

- Defines evaluation requirements, datasets, metrics, and thresholds.
- Maintains baseline results and the gate registry.
- Plans evaluation infrastructure before AI features.
- Approves threshold changes with justification.
- Blocks progression when evaluations fail or cannot run.
- Ensures evaluation data privacy and licensing.

### Coder

- Implements evaluation-compatible components.
- Adds component, workflow, and E2E cases.
- Runs fast evaluations and required real-model evaluations.
- Reports actual metrics, failures, tokens, latency, and cost.
- Does not modify thresholds or expected outputs to pass.
- Marks limitations honestly.

### Tester / Reviewer

- Independently executes fast and mandatory real-model evaluations.
- Uses held-out and adversarial cases.
- Verifies metric correctness and reproducibility.
- Detects dataset leakage, overfitting, mock substitution, and misleading claims.
- Checks threshold and baseline changes.
- Produces PASS/FAIL; cannot mark VERIFIED.

---

## 15. Task mapping

| Task | Evaluation responsibility |
|---|---|
| T-013 | Evaluation architecture, dataset registry, governance, seed corpus |
| T-013A | Component datasets and metric adapters |
| T-013B | Workflow evaluation suite |
| T-013C | End-to-end AI evaluation suite |
| T-013D | Adversarial/security evaluation suite |
| T-013E | LLM judge calibration and rubric registry |
| T-013F | Regression gate, baseline registry, threshold workflow |
| T-014 | Provider abstraction and deterministic mock |
| T-015 | Fast deterministic runner |
| T-016 | Structured-output validity/repair evaluation |
| T-017 | Real-model benchmark and architecture ablation A–E |
| T-018 | Prompt injection/adherence evaluation |
| T-019 | Evidence/claim-verifier evaluation |
| T-024/T-025 | Workflow lifecycle, cancellation, cleanup, budgets |
| T-026 | LangGraph routing/limits/HITL/checkpoint evaluation |
| T-030–T-037 | Per-tool component, workflow, E2E, regression gates |
| T-039 | Browser E2E only; AI E2E runs separately |
| T-046 | Adversarial/security suite |
| T-047 | Privacy evaluation |
| T-048 | Performance/cost/accuracy benchmark |
| T-054–T-057 | Phase 2/3 component, routing, and E2E evaluations |

---

## 16. Open evaluation decisions

| ID | Question | Status (owner 2026-12-16) | Owner |
|---|---|---|---|
| OQ-023 | Which separate open-weight judge model and budget? | **Open:** select through calibration and benchmarking, preferring a different model family; no specific judge model approved/installed yet (D-044). T-013E stays blocked until a candidate is available/approved. | Owner/AI lead |
| OQ-024 | Evaluation GPU/hardware and run frequency? | **Resolved for initial evaluations:** existing local Windows PC + native Ollama (RTX 3060 12 GB; D-043); run frequency follows baselines/regression gates (D-044). | Owner |
| OQ-025 | Human annotation capacity and review process? | **Resolved direction:** start with a manageable human-reviewed calibration dataset and propose an expansion plan based on observed errors and statistical uncertainty (D-044); existing calibration minimums remain unless owner-approved change. | Owner |
| OQ-026 | Is a framework (DeepEval/Ragas) needed, or custom only? | **Resolved:** custom deterministic evaluators first; defer frameworks (D-032). | AI lead |
| OQ-027 | Source/authorization for any non-synthetic data? | **Resolved for initial work:** synthetic, sanitized, versioned artifacts only (D-037/D-044); real data needs separate authorization. | Owner/legal |
| OQ-028 | Final thresholds and regression tolerances? | **Deferred:** establish real-model baselines first, then Manager requests final numeric threshold approval (D-044). §7 values remain unapproved proposals. | Owner |
| OQ-029 | Phase 2/3 evaluation timing? | **Deferred:** Phase 2/3 not authorized (T-053–T-057). | Owner |
| OQ-030 | Evaluation artifact retention and access? | **Initial:** repository-controlled, synthetic/sanitized/versioned, no external evaluator/telemetry (D-037/D-044); formal retention/access approval remains open. | Owner/security |

Until OQ-023/OQ-028 and remaining items are resolved, the thresholds in §7 are proposals. No task may
be marked VERIFIED on an unapproved threshold if the owner has reserved that decision. Real-model
baselines are recorded first; then the Manager requests final threshold approval (D-044).
