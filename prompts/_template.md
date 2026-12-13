# Task Prompt Template

Use this template for every task. Replace every `<...>` placeholder. Delete sections that do not
apply only when the task type makes them genuinely irrelevant, and state why in the prompt.

---

# T-xxx — `<Title>`

**Status:** `READY`
**Type:** AI | Non-AI
**Dependencies:** `<task IDs, all VERIFIED>` or `none`
**Decisions required:** `<IDs, all Accepted>` or `none`
**Evaluation gate:** `<EVALS.md section + suite IDs>` or `N/A — non-AI`

## 1. Read before editing

Read completely:

- `AGENTS.md`
- `SPEC.md` (the requirement IDs below)
- `EVALS.md` (for AI tasks)
- `ARCHITECTURE.md`
- `PRIVACY.md`
- `THREAT_MODEL.md`
- `DECISIONS.md`
- `NOTES.md` (this task's entry)
- `REVIEW.md`

If any document contradicts this prompt, stop and report the conflict. Do not guess.

## 2. Objective

`<One or two sentences. State the user-visible or system-visible outcome.>`

## 3. Requirements

| Requirement | What it demands |
|---|---|
| `<ID>` | `<short paraphrase>` |

## 4. Scope

`<Exact work. Bullet list.>`

## 5. Allowed paths

```text
<exact globs>
```

Any change outside these paths is a scope violation. Stop and ask.

## 6. Out of scope

`<Explicit exclusions: later tasks, features, dependencies, infra.>`

## 7. Evaluation gate (AI tasks only)

- **Component evaluation:** `<suite, dataset/version, metric, threshold, n>`
- **Workflow evaluation:** `<scenarios, assertions>`
- **End-to-end AI evaluation:** `<raw-input scenarios, final-output metric>`
- **Regression:** `<baseline ID, tolerance>`
- **Adversarial/security:** `<corpus, zero-tolerance checks>`
- **Performance/cost:** `<token, latency, memory, cost budget>`
- **Real-model evidence:** `<required command/environment>` or `N/A`
- **Fast deterministic evidence:** `<CI command>`

A mock run does not satisfy a real-model gate. If the real-model run cannot execute, report
`NOT RUN` and stop.

## 8. Numbered steps

1. `<step>`
2. `<step>`
3. `<step>`

## 9. Tests and commands

Fast / deterministic:

```powershell
<commands>
```

Real-model (only if required):

```powershell
<commands>
```

Negative and adversarial cases:

- `<case>`

## 10. Acceptance criteria

1. `<testable criterion>`
2. `<testable criterion>`

## 11. Privacy and security

- Data handled: `<...>`
- Storage: `<...>`
- Cleanup: `<...>`
- Threats addressed: `<TM IDs>`
- Prohibited: secrets, real personal data, payload logs, external telemetry, public AI/Redis ports.

## 12. STOP conditions

Stop and report if:

- A dependency is not `VERIFIED` or a required decision is not `Accepted`.
- Work requires an out-of-scope path, a new dependency, service, network call, or schema change.
- A secret, `.env` file, credential, or real personal data is encountered.
- A required real-model evaluation cannot run.
- Evaluation data, thresholds, or expected results would need to change to pass.
- The task cannot be completed honestly in one session.

## 13. Report

Write `reports/implementation/T-xxx.md` using the template in `AGENTS.md` §6, including:

- Exact commands and results, including failures.
- Acceptance-criteria evidence.
- Evaluation gate results with dataset/version, model, engine, quantization, hardware, date, `n`,
  uncertainty, and real-model status.
- Privacy/security review.
- Deviations, limitations, follow-ups.
- Recommended status `IMPLEMENTED` or `BLOCKED`. Never `VERIFIED`.

Then stop. Do not start the next task.
