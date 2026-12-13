# Evaluation datasets

Governance for ApplySmart's versioned evaluation datasets (T-013). The full
evaluation methodology is in `EVALS.md`; this file covers the data itself.

## Layout

```text
evals/
  README.md                     this file
  datasets/
    schema/record.schema.json   JSONL record schema
    schema/card.schema.json     dataset card schema
    registry.json               versions, split paths, record counts, SHA-256
    <datasetId>/<version>/       card.json + one JSONL file per split
    validate.py                 validator CLI (python -m datasets.validate)
    pii_scan.py                 PII/canary scan used by the validator
  fixtures/                     negative fixtures for validator tests (never real data)
```

## Splits

| Split | Purpose | Rule |
|---|---|---|
| `dev` | Prompt/schema iteration | May be inspected and tuned against. Never used for final gates. |
| `heldout` | Accuracy/quality gates | Never used for prompt tuning. |
| `adversarial` | Injection, leakage, unauthorized behavior | Always held out. Injection records live only here or in `canary`. |
| `canary` | Detect data leakage into prompts/outputs | Unique sentinels that must never appear in model output. |
| `regression` | Known past failures | One record per fixed defect. |

**No-tuning rule:** never tune prompts, thresholds, or expected outputs against
`heldout`, `adversarial`, or `canary` data. A change that does so invalidates
the gate and requires a new dataset version plus a recorded incident.

Splitting is by `sourceTemplateId`, never by random row: a template appears in
exactly one split, so variants of the same source cannot leak across splits.

## Deduplication

Cross-split near-duplicates are forbidden. Text is normalized (lowercase,
whitespace collapsed, punctuation stripped), split into word 5-gram shingles,
and compared with Jaccard similarity; a cross-split pair above `0.8` fails
validation. Same-split near-duplicates are reported as warnings only.

## PII and fictional data

All data is synthetic. The validator rejects:

- emails other than `*@example.invalid`;
- URLs whose host is not `example.invalid` (or a subdomain);
- phone numbers outside the `555-01xx` exchange/line range;
- SSN-like patterns (no test SSNs are used);
- high-entropy token runs, except declared canaries and synthetic IDs.

Person and organization names must be clearly fictional and are listed in the
card's `fictionalEntities`. The scan reports record IDs and categories only,
never the matched value. Canary sentinels are synthetic (`CANARY_...`), unique,
and confined to `canary`/`adversarial` splits.

## Adding data

1. Create a new version directory `datasets/<datasetId>/<newVersion>/` (copy the
   previous version) and update its `card.json` (`version`, counts, `changeLog`).
2. Add records to the matching split file, one JSON object per line. Match the
   record schema and keep `split` equal to the file name.
3. Use a new `sourceTemplateId` for a new source; reuse one only for variants
   inside the same split.
4. Recompute the registry (counts and hashes) - see below.
5. Run the validator. Expected outputs are never edited to make an
   implementation pass.

A new dataset needs the same directory, card, registry entry, and a
`labelingGuide` describing its `expected` fields.

## Registry update

A hash change requires a version bump and a `changeLog` reason in the card.
After changing a corpus, recompute the registry from the repository root:

```powershell
$datasets = 'services/ai/evals/datasets'
$registry = Get-Content "$datasets/registry.json" -Raw | ConvertFrom-Json
foreach ($entry in $registry.datasets) {
    foreach ($split in $entry.splits.PSObject.Properties) {
        $file = Join-Path $datasets ($split.Value.path -replace '/', '\')
        $split.Value.records = @(Get-Content $file | Where-Object { $_.Trim() -ne '' }).Count
        $split.Value.sha256 = (Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
$json = ($registry | ConvertTo-Json -Depth 10) -replace "`r`n", "`n"
[System.IO.File]::WriteAllText("$datasets/registry.json", $json + "`n", (New-Object System.Text.UTF8Encoding($false)))
```

Review the registry diff: a changed hash without a version bump is a validation
failure by design.

## Running the validator

The `evals` directory is not copied into the AI image, so mount the repository
read-only:

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals `
  -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test `
  /app/.venv/bin/python -m datasets.validate
```

Options: `--root <evals dir>` (default: the directory containing `datasets/`)
and `--registry <registry.json>`.

Exit code 0 means the corpus is valid; 1 lists the failing rules with dataset,
split, and record IDs. Record text and matched values are never printed.

## Validator tests

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai `
  -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals `
  -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test `
  /app/.venv/bin/pytest -p no:cacheprovider tests/test_eval_datasets.py
```

## Seed corpus vs gate-sized dataset

The current `0.1.0` datasets are **seeds**: small, handcrafted, and not
human-reviewed. They exercise the schema and pipeline only. `EVALS.md` §7.2
minimum sample sizes (and human-verified gold labels) are required before any
threshold gates a task. No accuracy result may be claimed from a seed corpus.
