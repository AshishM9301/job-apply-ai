<#
Regression harness for scripts/verify-structure.ps1 (T-002A, RV2-BLK-001).

Self-contained: no Pester, no external modules. Builds temporary trees under
$env:TEMP, runs the verifier as a child process, asserts exit codes and
messages, and always cleans up in finally.

Run from the repository root:
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-verify-structure.ps1
#>
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$verifierPath = Join-Path $scriptDir 'verify-structure.ps1'

if (-not (Test-Path -LiteralPath $verifierPath -PathType Leaf)) {
    Write-Host ('FAIL harness: verifier not found: {0}' -f $verifierPath)
    exit 1
}

# ---------------------------------------------------------------------------
# Mirror of the verifier's required lists (T-001 prompt sections 4 and 5).
# If the verifier's lists change, the V-01 case fails first, which flags drift.
# ---------------------------------------------------------------------------
$requiredDirs = @(
    'apps/web',
    'services/ai/src/api',
    'services/ai/src/graphs',
    'services/ai/src/nodes',
    'services/ai/src/tools',
    'services/ai/src/retrieval',
    'services/ai/src/models',
    'services/ai/src/schemas',
    'services/ai/src/validators',
    'services/ai/src/security',
    'services/ai/src/workers',
    'services/ai/tests',
    'services/ai/evals/datasets',
    'services/ai/evals/evaluators',
    'services/ai/evals/runners',
    'services/ai/evals/suites',
    'services/ai/evals/fixtures',
    'services/ai/evals/judges',
    'services/ai/evals/registry',
    'packages/contracts',
    'packages/encryption',
    'packages/ui',
    'infrastructure/compose',
    'reports/implementation',
    'reports/reviews',
    'reports/benchmarks',
    'scripts'
)

$requiredFiles = @(
    '.gitignore',
    '.editorconfig',
    '.gitattributes',
    '.node-version',
    'package.json',
    'pnpm-workspace.yaml',
    'tsconfig.base.json',
    'scripts/verify-structure.ps1',
    'apps/web/README.md',
    'services/ai/README.md',
    'packages/contracts/README.md',
    'packages/encryption/README.md',
    'packages/ui/README.md',
    'infrastructure/README.md'
)

$leafDirs = @(
    'services/ai/src/api',
    'services/ai/src/graphs',
    'services/ai/src/nodes',
    'services/ai/src/tools',
    'services/ai/src/retrieval',
    'services/ai/src/models',
    'services/ai/src/schemas',
    'services/ai/src/validators',
    'services/ai/src/security',
    'services/ai/src/workers',
    'services/ai/tests',
    'services/ai/evals/datasets',
    'services/ai/evals/evaluators',
    'services/ai/evals/runners',
    'services/ai/evals/suites',
    'services/ai/evals/fixtures',
    'services/ai/evals/judges',
    'services/ai/evals/registry',
    'infrastructure/compose',
    'reports/implementation',
    'reports/reviews',
    'reports/benchmarks'
)

# The verifier only requires these patterns, but the fixture uses the full
# scaffold ignore list so V-05 can remove exactly one line.
$gitignoreLines = @(
    '# fixture gitignore',
    '.env',
    '.env.*',
    '!.env.example',
    'node_modules/',
    '.next/',
    '__pycache__/',
    '.venv/',
    'coverage/'
)

$canary = 'CANARY_NOT_A_SECRET_' + [guid]::NewGuid().ToString('N')

$script:tempRoots = New-Object System.Collections.Generic.List[string]
$script:failedCases = 0

function New-Fixture {
    $rootPath = Join-Path $env:TEMP ('applysmart-vtest-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $rootPath -Force | Out-Null
    $script:tempRoots.Add($rootPath)

    foreach ($relative in $requiredDirs) {
        New-Item -ItemType Directory -Path (Join-Path $rootPath $relative) -Force | Out-Null
    }
    foreach ($relative in $requiredFiles) {
        $path = Join-Path $rootPath $relative
        New-Item -ItemType Directory -Path (Split-Path -Parent $path) -Force | Out-Null
        Set-Content -LiteralPath $path -Value 'fixture'
    }
    Set-Content -LiteralPath (Join-Path $rootPath '.gitignore') -Value $gitignoreLines
    foreach ($relative in $leafDirs) {
        $keep = Join-Path $rootPath (Join-Path $relative '.gitkeep')
        New-Item -ItemType Directory -Path (Split-Path -Parent $keep) -Force | Out-Null
        Set-Content -LiteralPath $keep -Value ''
    }
    return $rootPath
}

function Invoke-Verifier {
    param([string]$RootPath)
    $output = & powershell -NoProfile -ExecutionPolicy Bypass -File $verifierPath -Root $RootPath 2>&1 | Out-String
    $exitCode = $LASTEXITCODE
    return [pscustomobject]@{ ExitCode = $exitCode; Output = $output }
}

function Assert-Case {
    param([string]$Id, [bool]$Passed, [string]$Reason)
    if ($Passed) {
        Write-Host ('PASS {0}' -f $Id)
    }
    else {
        Write-Host ('FAIL {0} {1}' -f $Id, $Reason)
        $script:failedCases++
    }
}

function Get-TreeHash {
    param([string]$Path)
    $entries = @(Get-ChildItem -LiteralPath $Path -Recurse -Force | Sort-Object FullName | ForEach-Object {
        if ($_.PSIsContainer) {
            'D ' + $_.FullName
        }
        else {
            'F ' + $_.FullName + ' ' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        }
    })
    return ($entries -join "`n")
}

function Invoke-Case {
    param([string]$Id, [scriptblock]$Body)
    try {
        & $Body
    }
    catch {
        Assert-Case -Id $Id -Passed $false -Reason ('exception: ' + $_.Exception.Message)
    }
}

try {
    # V-01: full scaffold plus generated subtrees containing a secret-like file.
    Invoke-Case 'V-01' {
        $fx = New-Fixture
        New-Item -ItemType Directory -Path (Join-Path $fx 'node_modules/pkg') -Force | Out-Null
        Set-Content -LiteralPath (Join-Path $fx 'node_modules/pkg/.env') -Value ('TOKEN=' + $canary)
        New-Item -ItemType Directory -Path (Join-Path $fx '.next/cache') -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $fx '__pycache__') -Force | Out-Null
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-01' -Passed ($r.ExitCode -eq 0 -and $r.Output -match 'STRUCTURE OK' -and $r.Output -notmatch [regex]::Escape($canary)) -Reason ('exit=' + $r.ExitCode)
    }

    # V-02: a required directory is missing.
    Invoke-Case 'V-02' {
        $fx = New-Fixture
        Remove-Item -LiteralPath (Join-Path $fx 'services/ai/src/tools') -Recurse -Force
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-02' -Passed ($r.ExitCode -eq 1 -and $r.Output -match [regex]::Escape('Missing directory: services/ai/src/tools')) -Reason ('exit=' + $r.ExitCode)
    }

    # V-03: a required root file is missing.
    Invoke-Case 'V-03' {
        $fx = New-Fixture
        Remove-Item -LiteralPath (Join-Path $fx 'tsconfig.base.json') -Force
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-03' -Passed ($r.ExitCode -eq 1 -and $r.Output -match [regex]::Escape('Missing file: tsconfig.base.json')) -Reason ('exit=' + $r.ExitCode)
    }

    # V-04: a scaffold leaf directory is empty (no .gitkeep, no file).
    Invoke-Case 'V-04' {
        $fx = New-Fixture
        Remove-Item -LiteralPath (Join-Path $fx 'services/ai/tests/.gitkeep') -Force
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-04' -Passed ($r.ExitCode -eq 1 -and $r.Output -match 'Empty leaf directory') -Reason ('exit=' + $r.ExitCode)
    }

    # V-05: a required .gitignore pattern is missing.
    Invoke-Case 'V-05' {
        $fx = New-Fixture
        $remaining = @($gitignoreLines | Where-Object { $_ -ne 'coverage/' })
        Set-Content -LiteralPath (Join-Path $fx '.gitignore') -Value $remaining
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-05' -Passed ($r.ExitCode -eq 1 -and $r.Output -match 'missing required pattern: coverage/') -Reason ('exit=' + $r.ExitCode)
    }

    # V-06: a root .env is forbidden and its contents are never printed.
    Invoke-Case 'V-06' {
        $fx = New-Fixture
        Set-Content -LiteralPath (Join-Path $fx '.env') -Value ('SECRET=' + $canary)
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-06' -Passed ($r.ExitCode -eq 1 -and $r.Output -match 'Forbidden file present: \.env' -and $r.Output -notmatch [regex]::Escape($canary)) -Reason ('exit=' + $r.ExitCode)
    }

    # V-07: a nested project .env.local is forbidden and its contents are never printed.
    Invoke-Case 'V-07' {
        $fx = New-Fixture
        Set-Content -LiteralPath (Join-Path $fx 'apps/web/.env.local') -Value ('SECRET=' + $canary)
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-07' -Passed ($r.ExitCode -eq 1 -and $r.Output -match 'Forbidden file present:.*\.env\.local' -and $r.Output -notmatch [regex]::Escape($canary)) -Reason ('exit=' + $r.ExitCode)
    }

    # V-08: the scaffold without generated directories is still accepted.
    Invoke-Case 'V-08' {
        $fx = New-Fixture
        $r = Invoke-Verifier -RootPath $fx
        Assert-Case -Id 'V-08' -Passed ($r.ExitCode -eq 0 -and $r.Output -match 'STRUCTURE OK') -Reason ('exit=' + $r.ExitCode)
    }

    # V-09: two runs are identical and the verifier does not modify the tree.
    Invoke-Case 'V-09' {
        $fx = New-Fixture
        New-Item -ItemType Directory -Path (Join-Path $fx 'node_modules/pkg') -Force | Out-Null
        Set-Content -LiteralPath (Join-Path $fx 'node_modules/pkg/.env') -Value ('TOKEN=' + $canary)
        $before = Get-TreeHash -Path $fx
        $r1 = Invoke-Verifier -RootPath $fx
        $r2 = Invoke-Verifier -RootPath $fx
        $after = Get-TreeHash -Path $fx
        Assert-Case -Id 'V-09' -Passed ($r1.ExitCode -eq $r2.ExitCode -and $r1.Output -eq $r2.Output -and $before -eq $after) -Reason ('exit1=' + $r1.ExitCode + ' exit2=' + $r2.ExitCode)
    }
}
finally {
    foreach ($tempRoot in $script:tempRoots) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($script:failedCases -gt 0) {
    Write-Host ('{0} case(s) failed.' -f $script:failedCases)
    exit 1
}

Write-Host 'ALL CASES PASSED'
exit 0
