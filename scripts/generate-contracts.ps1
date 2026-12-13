# Contract generation: Pydantic (AI container) -> JSON Schema -> Zod/TypeScript.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
#
# -Check regenerates into a temporary directory, byte-compares with the
# committed artifacts, never overwrites them, and exits 1 on any difference.
[CmdletBinding()]
param(
    [switch]$Check
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$schemaPath = Join-Path $repoRoot 'packages/contracts/schemas/contracts.schema.json'
$generatedPath = Join-Path $repoRoot 'packages/contracts/src/generated/index.ts'
$generatorPath = Join-Path $PSScriptRoot 'generate-contracts.mjs'
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-StaleImageWarning {
    $createdText = (& docker image inspect applysmart-ai:test --format '{{.Created}}' 2> $null)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($createdText)) {
        return
    }
    $createdText = ($createdText | Select-Object -First 1).Trim()
    if ($createdText.Length -gt 20) {
        $createdText = $createdText.Substring(0, 19) + 'Z'
    }
    try {
        $created = [datetime]::Parse(
            $createdText,
            [System.Globalization.CultureInfo]::InvariantCulture,
            [System.Globalization.DateTimeStyles]::AdjustToUniversal
        )
    }
    catch {
        return
    }
    $schemasDir = Join-Path $repoRoot 'services/ai/src/schemas'
    $newest = Get-ChildItem -LiteralPath $schemasDir -Recurse -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    if ($null -ne $newest -and $newest.LastWriteTimeUtc -gt $created) {
        Write-Warning ('applysmart-ai:test may be stale; rebuild it: docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai')
    }
}

function Invoke-SchemaExport {
    Write-StaleImageWarning
    $stderrFile = [System.IO.Path]::GetTempFileName()
    $previousErrorAction = $ErrorActionPreference
    $exitCode = 1
    try {
        # Windows PowerShell 5.1 turns a native command's stderr into a
        # terminating error under 'Stop'; keep it non-terminating and capture it.
        $ErrorActionPreference = 'Continue'
        $stdout = @(& docker run --rm applysmart-ai:test sh -c 'PYTHONPATH=src .venv/bin/python -m schemas.export' 2> $stderrFile)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousErrorAction
        if ($exitCode -ne 0) {
            Write-Host ('Schema export failed (exit {0}). stderr:' -f $exitCode)
            if (Test-Path -LiteralPath $stderrFile) {
                Get-Content -LiteralPath $stderrFile | ForEach-Object { Write-Host $_ }
            }
        }
        Remove-Item -LiteralPath $stderrFile -Force -ErrorAction SilentlyContinue
    }
    if ($exitCode -ne 0) {
        exit 1
    }
    return (($stdout -join "`n") + "`n")
}

function Test-FileEquals {
    param([string]$Left, [string]$Right)
    $leftBytes = [System.IO.File]::ReadAllBytes($Left)
    $rightBytes = [System.IO.File]::ReadAllBytes($Right)
    if ($leftBytes.Length -ne $rightBytes.Length) { return $false }
    for ($index = 0; $index -lt $leftBytes.Length; $index++) {
        if ($leftBytes[$index] -ne $rightBytes[$index]) { return $false }
    }
    return $true
}

$schemaText = Invoke-SchemaExport

if ($Check) {
    $tempDir = Join-Path $env:TEMP ('applysmart-contracts-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    try {
        $tempSchema = Join-Path $tempDir 'contracts.schema.json'
        [System.IO.File]::WriteAllText($tempSchema, $schemaText, $utf8NoBom)

        $differences = New-Object System.Collections.Generic.List[string]
        if (-not (Test-Path -LiteralPath $schemaPath)) {
            $differences.Add('packages/contracts/schemas/contracts.schema.json (missing)')
        }
        elseif (-not (Test-FileEquals -Left $tempSchema -Right $schemaPath)) {
            $differences.Add('packages/contracts/schemas/contracts.schema.json')
        }

        & node $generatorPath --schema $tempSchema --out $generatedPath --check
        if ($LASTEXITCODE -ne 0) {
            $differences.Add('packages/contracts/src/generated/index.ts')
        }

        if ($differences.Count -gt 0) {
            Write-Host 'Contract drift detected in:'
            foreach ($difference in $differences) {
                Write-Host ('  - {0}' -f $difference)
            }
            exit 1
        }
        Write-Host 'Contracts are up to date.'
        exit 0
    }
    finally {
        Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

New-Item -ItemType Directory -Path (Split-Path -Parent $schemaPath), (Split-Path -Parent $generatedPath) -Force | Out-Null
[System.IO.File]::WriteAllText($schemaPath, $schemaText, $utf8NoBom)

& node $generatorPath
if ($LASTEXITCODE -ne 0) {
    exit 1
}
Write-Host 'Contract artifacts generated.'
exit 0
