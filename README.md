# ApplySmart — Agentic AI Career Toolbox

A privacy-first, open-source AI career toolbox powered by local LLMs and agentic workflows.

ApplySmart aims to provide an iLovePDF-like experience for job seekers. Users can analyze resumes, understand job requirements, generate tailored resumes, answer application questionnaires, and manage job applications without creating an account.

## Project Objectives

- Provide independent AI tools without mandatory authentication.
- Use self-hosted open-weight language models instead of relying on commercial LLM APIs.
- Improve accuracy through structured extraction, RAG, agentic workflows, and deterministic verification.
- Minimize inference time, token consumption, and infrastructure costs.
- Protect user information through encryption, data minimization, and temporary server-side processing.
- Prevent fabricated professional experience and unsupported resume claims.
- Continuously measure and improve AI accuracy, reliability, latency, token consumption, and inference cost.
- Give users complete control over their stored career information.

## Product Principles

1. No mandatory registration or login.
2. Every tool must work independently.
3. Persistent personal data storage must be optional.
4. AI-generated professional claims must be supported by evidence.
5. Deterministic code must be preferred over LLM calls whenever possible.
6. Agentic workflows must be bounded, observable, and testable.
7. External actions must require appropriate user authorization.
8. Privacy, accuracy, and efficiency must take priority over unnecessary architectural complexity.
9. Every AI capability must be evaluated against versioned datasets and explicit gates before it is considered complete. Unmeasured accuracy improvements must not be claimed.

## Features

### Phase 1 — Foundation and Core Tools

- **Resume Analyzer:** Upload a resume and extract structured professional information.
- **JD Analyzer:** Extract mandatory requirements, optional requirements, responsibilities, and qualifications.
- **Gap Finder:** Compare resume evidence against job requirements and identify missing or partially matched skills.
- **JD Questionnaire:** Answer application questions using verified professional information and previously saved answers.
- **Resume Creator:** Generate evidence-backed resumes tailored to specific job descriptions.
- **Cover Letter Generator:** Generate personalized cover letters using verified career information.
- **Personal Vault:** Optionally save career information in encrypted browser storage.
- **PDF Export:** Generate downloadable professional resumes.

### Phase 2 — Integrations and Tracking

- Email Assistant.
- Gmail authorization and email sending.
- Application Tracker.
- Email-based application status tracking.
- GitHub Project Analyzer and Tracker.
- Resume version history.
- Application analytics.

### Phase 3 — Advanced Agentic Features

- Conversational Career Assistant.
- Multi-tool workflow orchestration.
- Custom workflow builder.
- Interview preparation.
- Skill development recommendations.
- Portfolio content generation.
- Application follow-up recommendations.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Application architecture | T3 Stack |
| Public application API | tRPC |
| UI | Tailwind CSS, shadcn/ui |
| Client storage | IndexedDB, Dexie.js |
| Encryption | AES-256-GCM |
| Key derivation | Argon2id |
| AI backend | Python, FastAPI |
| AI orchestration | LangGraph |
| LLM integration | LangChain |
| Development inference | Native Windows Ollama (owner-managed models); deterministic mock is the default |
| Production inference | Ollama or vLLM |
| Initial language model | Qwen3 8B or benchmark-selected alternative |
| Embedding model | Deferred; only if an ablation justifies it (D-008) |
| Vector retrieval | FAISS or in-memory similarity search |
| Temporary job queue | Redis |
| PDF extraction | PDF.js |
| PDF generation | Existing PDF service or client-side rendering |
| Schema validation | Pydantic, Zod |
| Evaluation | Versioned JSONL datasets, deterministic evaluators, Pytest, separate real-model runs, Playwright for browser E2E |
| Evaluation frameworks | Custom-first; DeepEval/Ragas only if a documented gap justifies them |
| Testing | Pytest, Vitest, Playwright |
| Deployment | Docker Compose |

Technology choices are initial recommendations. Changes must be justified through architectural requirements, security considerations, or benchmark results.

## System Architecture

```mermaid
flowchart TD
    U[User Browser] --> WEB[Next.js Application]
    WEB <--> VAULT[Encrypted Personal Vault]
    WEB --> API[tRPC API]
    API --> SESSION[Anonymous Session Management]
    SESSION --> QUEUE[Temporary Job Queue]
    QUEUE --> PY[Python AI Service]
    PY --> LG[LangGraph Workflows]
    LG --> LLM[Local LLM]
    LG --> RAG[Temporary Retrieval Index]
    LG --> TOOLS[Restricted Tools]
    LG --> VERIFY[Output Validation]
    VERIFY --> RESULT[Workflow Results]
    RESULT --> WEB
    RESULT --> CLEANUP[Automatic Cleanup]
```

### Architecture Responsibilities

**Next.js and tRPC**

- User interface and independent tool pages.
- Anonymous session management.
- Input validation.
- Rate limiting and abuse prevention.
- Workflow submission and progress reporting.
- Personal Vault management.
- User approvals and result presentation.

**Python and FastAPI**

- AI workflow execution.
- LangGraph orchestration.
- Model integration.
- Structured extraction.
- Retrieval and embeddings.
- Output verification.
- Evaluation and performance measurement.

**Inference Service**

- Run self-hosted open-weight models.
- Remain inaccessible directly from the public internet.
- Support configurable model selection.
- Enforce context, generation, and concurrency limits.

**Temporary Infrastructure**

- Session-isolated workflow state.
- Temporary retrieval indexes.
- Job execution and cancellation.
- Automatic expiration and cleanup.

## Agentic AI Architecture

ApplySmart uses a hybrid architecture rather than treating every operation as an autonomous agent.

| Feature | Execution Pattern |
|---|---|
| PDF extraction | Deterministic processing |
| Resume analysis | Structured LLM extraction |
| JD analysis | Structured LLM extraction |
| Questionnaire | Exact retrieval, RAG, conditional generation |
| Gap Finder | Conditional workflow |
| Resume generation | Planner, generator, verifier |
| Email classification | Pattern matching with LLM fallback |
| Application matching | Deterministic matching with conditional reasoning |
| GitHub analysis | Bounded tool-calling agent |
| Career assistant | Orchestrator with reusable subgraphs |

Each workflow must define:

- Input and output schemas.
- Allowed tools.
- Execution state.
- Conditional routing.
- Maximum execution steps.
- Retry limits.
- Timeout and cancellation behavior.
- Validation requirements.
- Failure and recovery behavior.
- Human approval requirements where applicable.

Avoid unbounded reflection, unnecessary agent communication, and repeated analysis of unchanged information.

## Career Knowledge Base

Professional information must be represented as structured, evidence-backed facts.

Potential evidence sources include:

- Uploaded resumes.
- User-confirmed information.
- Previous questionnaire answers.
- GitHub repositories.
- Project descriptions.
- Certifications.
- Employment history.

Every generated professional claim should reference its supporting evidence.

Unknown information must remain unknown. The system must not invent experience, skills, qualifications, employers, achievements, or numerical metrics.

## Personal Vault

The Personal Vault is optional and does not require an ApplySmart account.

It may contain:

- Personal information.
- Professional profile.
- Skills and experience.
- Projects and certifications.
- Original resumes.
- Generated resume versions.
- Saved questionnaire answers.
- Saved job descriptions.
- Application history.
- User preferences.

Vault information must be encrypted before persistent browser storage.

The vault must support:

- Creation and unlocking.
- Automatic locking.
- Passphrase changes.
- Encrypted import and export.
- Individual record deletion.
- Complete vault deletion.
- Clear warnings about forgotten passphrases and browser storage loss.

Encryption must use established libraries and authenticated encryption. Cryptographic implementations must not be invented by the application.

## Privacy and Security

ApplySmart must not require a centralized user profile database.

The default deployment uses hosted open-weight models. Therefore, the server may temporarily process plaintext professional information. The application must not claim zero-knowledge processing.

### Requirements

- Remove unnecessary personal identifiers before inference wherever practical.
- Store persistent personal information in the encrypted browser vault.
- Do not permanently store user resumes or career embeddings on the server.
- Use secure anonymous session cookies and ownership checks.
- Isolate workflow state between sessions.
- Never expose inference services directly to the internet.
- Disable sensitive request and response logging.
- Avoid external tracing or telemetry containing personal information.
- Implement automatic cleanup for successful, failed, cancelled, and expired workflows.
- Provide explicit session deletion.
- Protect temporary storage, queues, and checkpoints.
- Treat uploaded documents, emails, job descriptions, and repository content as untrusted data.
- Restrict tool permissions and network access.
- Prevent prompt injection from triggering unauthorized actions.
- Require explicit approval before sending emails.
- Use minimal OAuth permissions.
- Do not persist OAuth refresh tokens on the server during the MVP.
- Perform dependency and security checks.

Temporary data retention should be configurable, with an initial maximum retention target of 30 minutes after workflow completion.

Deletion behavior must account for queues, checkpoints, temporary files, logs, backups, and failed jobs.

## Performance Targets

The following are initial engineering targets, not measured benchmarks.

| Feature | Accuracy target | Token budget | Latency target |
|---|---:|---:|---:|
| Resume Analyzer | 95–98% | 2–4K | 10–25s |
| JD Analyzer | 93–97% | 1.5–3K | 5–15s |
| JD Questionnaire | 90–96% | 2–5K | 10–30s |
| Gap Finder | 90–95% | 3–6K | 15–35s |
| Resume Creator | 90–95% | 6–12K | 30–75s |
| Cover Letter | 92–97% | 2–4K | 10–25s |
| Email Assistant | 95–98% | 1–2K | 5–15s |
| GitHub Analyzer | 85–95% | 8–20K | 30–120s |
| Full Application Workflow | 90–95% | 12–22K | 60–150s |

Latency estimates assume a capable GPU, a warm quantized 7B/8B model, and limited concurrency. Actual performance must be benchmarked on the deployment hardware.

Accuracy must be defined independently for each feature using appropriate evaluation metrics.

Additional acceptance targets:

- Zero unsupported resume claims accepted on the evaluation dataset.
- Zero unauthorized email actions.
- Zero cross-session data exposure.
- At least 99% valid structured responses on the evaluation dataset.
- Bounded retries and predictable resource consumption.

## Evaluation-Driven Development (EDD)

Evaluation is a first-class architectural requirement, not a post-implementation QA step. Unit and
integration tests remain necessary, but they are insufficient for probabilistic AI behavior. Every
AI component and workflow must be independently measurable, versioned, regression-tested, and gated.

`EVALS.md` is the authoritative evaluation specification. The seven mandatory evaluation layers are:

1. **Component evaluations** — extraction, retrieval, generation, verification, structured output,
   routing, and other independently testable AI capabilities.
2. **Workflow evaluations** — LangGraph state transitions, conditional routing, tool selection,
   retries, failure recovery, human-in-the-loop interruptions, checkpoint behavior, cancellation,
   timeouts, cleanup, and execution/token budgets.
3. **End-to-end AI evaluations** — complete workflows starting from original user inputs, measuring
   final quality, factual correctness, evidence preservation, unsupported claims, latency, tokens,
   and estimated cost. These are distinct from browser-level Playwright tests.
4. **Regression evaluations** — held-out baselines compared on every AI change.
5. **Adversarial and security evaluations** — prompt injection, cross-session access, unauthorized
   actions, data exfiltration, unsafe tool selection, and judge manipulation.
6. **Performance and cost evaluations** — P50/P95/P99 latency, GPU/memory use, tokens, calls,
   retries, and cost per operation on named hardware.
7. **Ablation evaluations** — isolate the contribution of each architectural component.

Every AI-related task defines its component, workflow, and end-to-end coverage; baseline comparison;
accuracy thresholds; token and latency budgets; and regression tolerance. A task cannot be marked
VERIFIED if mandatory evaluations fail or cannot be executed. Mocks may support fast CI but may never
silently replace the required real-model evaluation.

### Evaluation methodology

- Use deterministic evaluators wherever possible.
- Use manually verified ground truth for factual tasks.
- Use LLM-as-a-Judge only for semantic or subjective qualities, calibrated against human-reviewed
  examples and never as the sole evaluator of the same model's output.
- Separate development datasets from held-out and adversarial datasets. Do not tune on held-out data.
- Use synthetic, anonymized, or explicitly authorized data. Never expose private evaluation data to
  unauthorized external models or telemetry services.
- Record model name, version, quantization, prompt version, dataset version, inference settings,
  hardware, execution date, sample size, and uncertainty.

### Architecture comparisons

Establish reproducible baselines using identical held-out datasets and comparable model settings:

- **A. Single prompting**
- **B. Structured prompting**
- **C. Structured prompting with RAG**
- **D. LangGraph with RAG**
- **E. LangGraph with RAG and verification**

Each additional component must demonstrate a measurable improvement that justifies its latency,
token, and infrastructure cost. Agentic workflows are not assumed to be more accurate.

### Required metrics

Precision, recall, F1, exact match, Retrieval Recall@K, evidence-supported claim rate, unsupported
claim rate, claim-verifier false-positive/false-negative rates, structured output validity, workflow
completion rate, tool selection accuracy, retry frequency, input/output/reasoning tokens where
available, number of model calls, P50/P95/P99 latency, GPU/memory consumption, estimated cost per
operation, and end-to-end task success rate.

No performance or accuracy improvement may be claimed without a reproducible report in
`reports/benchmarks/`. Threshold changes require documented Manager approval and justification; they
may not be weakened merely to make an implementation pass.

## Proposed Repository Structure

```text
applysmart/
├── README.md
├── AGENTS.md
├── SPEC.md
├── ARCHITECTURE.md
├── PRIVACY.md
├── THREAT_MODEL.md
├── NOTES.md
├── REVIEW.md
├── DECISIONS.md
├── EVALS.md
├── apps/
│   └── web/
├── services/
│   └── ai/
│       ├── src/
│       │   ├── api/
│       │   ├── graphs/
│       │   ├── nodes/
│       │   ├── tools/
│       │   ├── retrieval/
│       │   ├── models/
│       │   ├── schemas/
│       │   ├── validators/
│       │   ├── security/
│       │   └── workers/
│       ├── tests/
│       └── evals/
│           ├── datasets/
│           ├── evaluators/
│           ├── runners/
│           ├── suites/
│           ├── fixtures/
│           ├── judges/
│           └── registry/
├── packages/
│   ├── contracts/
│   ├── encryption/
│   └── ui/
├── infrastructure/
├── prompts/
├── reports/
│   ├── implementation/
│   ├── reviews/
│   └── benchmarks/
├── docker-compose.yml
└── .env.example
```

The directory structure is established by T-001. Changes require a recorded decision and must respect
the boundaries in `ARCHITECTURE.md`.

## AI-Assisted Development

The project is developed using three independent OpenCode sessions.

### Manager

- Owns architectural planning and task sequencing.
- Converts requirements into bounded implementation tasks.
- Defines acceptance criteria, evaluation requirements, and acceptance thresholds.
- Maintains baseline results and approves threshold changes.
- Plans evaluation infrastructure before AI feature implementation.
- Tracks dependencies and blockers.
- Evaluates implementation and review reports.
- Authorizes progression only after mandatory evaluation gates pass.

### Coder

- Implements one approved task at a time.
- Follows the defined architecture and scope.
- Builds evaluation-compatible components.
- Adds relevant component, workflow, and end-to-end evaluation cases.
- Adds or updates relevant unit and integration tests.
- Runs required validation and fast deterministic evaluations.
- Reports actual accuracy, latency, token consumption, and cost, including failures.
- Reports implementation results and limitations.
- Does not approve its own implementation.

### Tester / Code Reviewer

- Independently inspects the implementation.
- Runs required tests, evaluations, and additional relevant edge cases.
- Independently executes mandatory held-out and adversarial evaluations.
- Verifies metric correctness, reproducibility, dataset separation, and baseline comparisons.
- Detects dataset leakage, overfitting, mock substitution, and misleading benchmark claims.
- Reviews architecture, security, privacy, and performance.
- Identifies unsupported claims and incomplete acceptance criteria.
- Produces an independent PASS or FAIL verdict.
- Does not silently modify production code.

## Development Lifecycle

```mermaid
flowchart TD
    M[Manager defines task and evaluation gates] --> C[Coder implements task]
    C --> E[Coder runs fast tests and required evaluations]
    E --> T[Tester independently runs mandatory evaluations]
    T --> D{Review verdict}
    D -->|FAIL| F[Manager creates fix task]
    F --> C
    D -->|PASS| V[Manager verifies acceptance and evaluation gates]
    V --> N[Mark task VERIFIED]
    N --> M
```

AI-related tasks additionally require real-model gate evidence before `VERIFIED`. A fast mock suite
is not a substitute. If the required real-model evaluation cannot be executed, the task remains
`BLOCKED`, not verified.

Task statuses:

- TODO
- READY
- IN_PROGRESS
- IMPLEMENTED
- IN_REVIEW
- BLOCKED
- VERIFIED

A task is not complete merely because the coder reports success.

A task becomes VERIFIED only after independent review and manager acceptance. For AI-related tasks,
the independent review must include the mandatory real-model evaluations and baseline comparison
defined in `EVALS.md`.

## Local Development Modes

| Mode | Command | Inference | Needs a GPU in Docker |
|---|---|---|---|
| A — Mock (default) | `docker compose up -d` | Deterministic mock inside the AI service | No |
| B — Native Ollama | `docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml up -d` | Owner's native Windows Ollama at `host.docker.internal:11434` | No |
| C — Containerized inference (optional, future) | `docker compose --profile ollama up -d` | `inference` service | Yes |

Mode B is for local real-model work and evaluations; the application and the evaluation runner stay
containerized. It starts no inference container and downloads no model. Ollama must be reachable from
Docker (`OLLAMA_HOST=0.0.0.0:11434`) with Windows Firewall restricted to the Docker subnet for port
11434; see `ARCHITECTURE.md` §16.4. Mock remains the default for CI and tests, and a mock run is never
evidence of model quality.

## Existing Projects

The following projects may provide reusable implementations and architectural lessons:

- ApplySmart: https://jobai.ashishmahto.com/
- Existing T3 application: https://github.com/AshishM9301/job-apply-t3
- PDF Service: https://github.com/AshishM9301/pdf-service
- Gap Finder: https://github.com/AshishM9301/gap-finder

Existing implementations must be inspected before reuse. Their security, compatibility, and correctness must not be assumed.

## Project Status

Planning and architecture definition, including the evaluation architecture.

Implementation begins after the product specification, architecture, privacy model, threat model,
evaluation specification (`EVALS.md`), and initial task board have been reviewed. Evaluation
infrastructure is an early milestone and must exist before AI feature implementation.

## License

Apache-2.0 (approved in principle by the owner on 2026-12-16, subject to dependency and reused-code
license compatibility checks before public release; see `DECISIONS.md` D-029).