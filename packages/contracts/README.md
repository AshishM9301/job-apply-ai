# @applysmart/contracts

Cross-boundary contracts shared by `apps/web` and `services/ai`.

Pydantic v2 models in `services/ai/src/schemas/` are the single source of truth.
JSON Schema is exported from the AI container, and Zod schemas plus inferred
TypeScript types are generated into `src/generated/index.ts`.

## Never hand-edit generated files

`schemas/contracts.schema.json` and `src/generated/index.ts` are generated. They
carry a header with the source schema hash and are overwritten on every run.
Edit the Pydantic models instead.

## Rebuild the AI test image first

Generation runs the export inside `applysmart-ai:test`. That image is **not**
rebuilt automatically, so a stale image silently exports an outdated schema.
Rebuild it before generating or checking:

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
```

The generation script prints a warning when the image is older than the newest
file under `services/ai/src/schemas`.

## Regenerate

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1
```

Requirements: Docker (the AI test image above) and Node. Python never runs on
the host.

## Drift check

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
```

Exit code 0 means the committed artifacts match the source; 1 lists the
differing files. T-006 wires this into CI.

## Inliner unit tests

`json-schema-to-zod` 2.8.1 no longer resolves `$ref`/`$defs`, so the generator
inlines references before conversion (Manager-approved 2026-12-13). The inliner
is covered by Node's built-in test runner:

```powershell
node --test scripts/generate-contracts.test.mjs
```

## Versioning policy

Every **top-level response envelope** (`ErrorResponse`, `JobCreated`,
`JobStatus`) carries `schemaVersion` as a literal string, starting at `1.0.0`.
Nested components such as `ErrorBody` do not. The rule is enforced by tests on
both sides: the Python suite asserts `schemaVersion` in the JSON Schema of
every `TOP_LEVEL_CONTRACTS` entry, and the TypeScript suite asserts it in each
generated Zod object shape and its inferred type.

Semantic versioning:

- **Breaking** (removed/renamed field, stricter type, changed meaning) - major.
- **Additive** (new optional field, new enum member) - minor.
- **Editorial** (description, docs) - patch.

A breaking change requires a new task and a version bump in the Pydantic model.

## Conventions

- Python attribute names are snake_case; wire names are camelCase via the
  `to_camel` alias generator. Serialization uses aliases by default
  (`serialize_by_alias=True`), so `model_dump()` produces the wire format.
- `ErrorBody.requestId` is the one camelCase attribute: the existing API error
  handler constructs it by that keyword and mypy checks constructor names.
- Dates are ISO-8601 UTC strings (`AwareDatetime`).
- Unknown fields are rejected on both sides.
- Fixtures live in `services/ai/tests/fixtures/contracts/{valid,invalid}` (the AI
  container context is `services/ai`, so both suites can only share files
  inside it) and are validated by both the Pytest and Vitest suites. Fixture
  names must stay identical across suites.
