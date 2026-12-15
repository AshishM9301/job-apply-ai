# Offline fixture tests for the CI helpers. No repo mutation, no network.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
. (Join-Path $PSScriptRoot 'secret-scan.ps1')
. (Join-Path $PSScriptRoot 'audit-gate.ps1')
. (Join-Path $PSScriptRoot 'lockfile-check.ps1')
. (Join-Path $PSScriptRoot 'workflow-lint.ps1')

$script:passed = 0
$script:failed = 0

function Assert-True {
    param([bool]$Condition, [string]$Name)
    if ($Condition) {
        Write-Host ('PASS: {0}' -f $Name)
        $script:passed++
    }
    else {
        Write-Host ('FAIL: {0}' -f $Name)
        $script:failed++
    }
}

function New-TempRoot {
    $path = Join-Path ([System.IO.Path]::GetTempPath()) ('applysmart-ci-' + [guid]::NewGuid().ToString('N'))
    [System.IO.Directory]::CreateDirectory($path) | Out-Null
    return $path
}

function Write-Fake {
    param([string]$Path, [string]$Content)
    $parent = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $parent)) {
        [System.IO.Directory]::CreateDirectory($parent) | Out-Null
    }
    [System.IO.File]::WriteAllText($Path, $Content)
}

$root = New-TempRoot
$lockRoot = $null
$wfRoot = $null
try {
    # --- Secret scan -------------------------------------------------------
    $aws = 'AKIASYNTHETIC0000000'
    $github = 'ghp_SYNTHETICGHTOKEN0000'
    Write-Fake -Path (Join-Path $root 'seed.txt') -Content (
        "# SYNTHETIC_AWS_CANARY`n$aws`n# SYNTHETIC_GITHUB_CANARY`n$github`n# SYNTHETIC_PRIVATE_KEY_CANARY`n-----BEGIN PRIVATE KEY-----`n"
    )
    $seedPath = Join-Path $root 'seed.txt'
    $scan = Test-SecretScan -Root $root -Paths @($seedPath)
    Assert-True (-not $scan.Pass) 'secret scan rejects seeded credentials'
    $joined = ($scan.Findings -join "`n")
    Assert-True ($joined -match 'seed.txt:2:aws_access_key') 'absolute explicit path is scanned'
    Assert-True ($joined -match ':2:aws_access_key') 'secret scan reports line and pattern'
    Assert-True ($joined -notmatch [regex]::Escape($aws)) 'secret scan never prints AWS value'
    Assert-True ($joined -notmatch [regex]::Escape($github)) 'secret scan never prints token value'
    Assert-True ($joined -notmatch 'BEGIN PRIVATE KEY') 'secret scan never prints key body'

    $placeholder = Test-SecretScan -Root $repoRoot
    Assert-True ($placeholder.Pass) 'current tree passes secret scan'

    # --- Audit gate --------------------------------------------------------
    $high = Join-Path $root 'high.json'
    Write-Fake -Path $high -Content '{"advisories":{"a":{"severity":"high"}}}'
    $critical = Join-Path $root 'critical.json'
    Write-Fake -Path $critical -Content '{"advisories":{"a":{"severity":"critical"}}}'
    $moderate = Join-Path $root 'moderate.json'
    Write-Fake -Path $moderate -Content '{"advisories":{"a":{"severity":"moderate"}}}'
    $clean = Join-Path $root 'clean.json'
    Write-Fake -Path $clean -Content '{"advisories":{}}'
    $bad = Join-Path $root 'bad.json'
    Write-Fake -Path $bad -Content 'not json'
    Assert-True (-not (Test-PnpmAudit -Path $high).Pass) 'pnpm audit fails on high'
    Assert-True (-not (Test-PnpmAudit -Path $critical).Pass) 'pnpm audit fails on critical'
    Assert-True ((Test-PnpmAudit -Path $moderate).Pass) 'pnpm audit allows moderate only'
    Assert-True ((Test-PnpmAudit -Path $clean).Pass) 'pnpm audit passes clean'
    Assert-True (-not (Test-PnpmAudit -Path $bad).Pass) 'pnpm audit fails malformed'
    Assert-True (-not (Test-PnpmAudit -Path (Join-Path $root 'missing.json')).Pass) 'pnpm audit fails missing'

    $pipBad = Join-Path $root 'pip-bad.json'
    Write-Fake -Path $pipBad -Content '{"dependencies":[{"name":"SYNTHETIC_PKG","version":"1.0","vulns":[{"id":"SYNTHETIC_VULN"}]}]}'
    $pipClean = Join-Path $root 'pip-clean.json'
    Write-Fake -Path $pipClean -Content '{"dependencies":[]}'
    Assert-True (-not (Test-PipAudit -Path $pipBad).Pass) 'pip audit fails on any vuln'
    Assert-True ((Test-PipAudit -Path $pipClean).Pass) 'pip audit passes clean'
    Assert-True (-not (Test-PipAudit -Path $bad).Pass) 'pip audit fails malformed'

    $trivyBad = Join-Path $root 'trivy-bad.json'
    Write-Fake -Path $trivyBad -Content '{"Results":[{"Vulnerabilities":[{"Severity":"CRITICAL","VulnerabilityID":"SYNTHETIC_CVE"}]}]}'
    $trivyClean = Join-Path $root 'trivy-clean.json'
    Write-Fake -Path $trivyClean -Content '{"Results":[]}'
    Assert-True (-not (Test-TrivyReport -Path $trivyBad).Pass) 'image gate fails on critical'
    Assert-True ((Test-TrivyReport -Path $trivyClean).Pass) 'image gate passes clean'
    Assert-True (-not (Test-TrivyReport -Path $bad).Pass) 'image gate fails malformed'

    # --- Lockfile check ----------------------------------------------------
    $lockRoot = New-TempRoot
    foreach ($relative in @('package.json', 'pnpm-lock.yaml', 'apps/web/package.json', 'services/ai/uv.lock', 'apps/web/Dockerfile', 'services/ai/Dockerfile')) {
        $target = Join-Path $lockRoot $relative
        $parent = Split-Path -Parent $target
        if (-not (Test-Path -LiteralPath $parent)) { [System.IO.Directory]::CreateDirectory($parent) | Out-Null }
        Copy-Item -LiteralPath (Join-Path $repoRoot $relative) -Destination $target
    }
    Assert-True ((Test-Lockfiles -Root $lockRoot).Pass) 'lockfile check passes current files'
    $manifest = Join-Path $lockRoot 'apps/web/package.json'
    $content = [System.IO.File]::ReadAllText($manifest).Replace('"zod": "4.6.7"', '"zod": "9.9.9"')
    Write-Fake -Path $manifest -Content $content
    Assert-True (-not (Test-Lockfiles -Root $lockRoot).Pass) 'lockfile check fails changed specifier'
    Remove-Item -LiteralPath (Join-Path $lockRoot 'pnpm-lock.yaml') -Force
    Assert-True (-not (Test-Lockfiles -Root $lockRoot).Pass) 'lockfile check fails missing lock'

    # --- Workflow lint -----------------------------------------------------
    $wfRoot = New-TempRoot
    [System.IO.Directory]::CreateDirectory((Join-Path $wfRoot '.github/workflows')) | Out-Null
    $workflowPath = Join-Path $wfRoot '.github/workflows/ci.yml'
    $lockPath = Join-Path $wfRoot 'actions.lock.json'
    Copy-Item -LiteralPath (Join-Path $repoRoot '.github/workflows/ci.yml') -Destination $workflowPath
    Copy-Item -LiteralPath (Join-Path $repoRoot 'scripts/ci/actions.lock.json') -Destination $lockPath
    Assert-True ((Test-WorkflowLint -WorkflowPath $workflowPath -LockPath $lockPath).Pass) 'workflow lint passes current workflow'

    $originalWorkflow = [System.IO.File]::ReadAllText($workflowPath)
    $variants = @(
        @{ Name = 'unlisted action'; Text = $originalWorkflow -replace 'actions/checkout@v4.2.2', 'actions/checkout@v9' },
        @{ Name = 'id-token write'; Text = $originalWorkflow -replace '  contents: read', "  contents: read`n  id-token: write" },
        @{ Name = 'issues write'; Text = $originalWorkflow -replace '  contents: read', "  contents: read`n  issues: write" },
        @{ Name = 'deployments write'; Text = $originalWorkflow -replace '  contents: read', "  contents: read`n  deployments: write" },
        @{ Name = 'read-all'; Text = $originalWorkflow -replace '  contents: read', '  read-all' },
        @{ Name = 'write-all'; Text = $originalWorkflow -replace '  contents: read', '  write-all' },
        @{ Name = 'empty permissions'; Text = $originalWorkflow -replace '(?s)permissions:\s*\n\s*contents: read', 'permissions: {}' },
        @{ Name = 'extra read scope'; Text = $originalWorkflow -replace '  contents: read', "  contents: read`n  actions: read" },
        @{ Name = 'job-level write'; Text = $originalWorkflow -replace '  verify:', "  verify:`n    permissions:`n      id-token: write" },
        @{ Name = 'inline write'; Text = $originalWorkflow -replace '(?s)permissions:\s*\n\s*contents: read', 'permissions: {contents: read, id-token: write}' },
        @{ Name = 'pull_request_target'; Text = $originalWorkflow -replace 'pull_request:', 'pull_request_target:' },
        @{ Name = 'secret interpolation'; Text = $originalWorkflow -replace 'name: Checkout', 'name: ${{ secrets.TOKEN }}' }
    )
    foreach ($variant in $variants) {
        Write-Fake -Path $workflowPath -Content $variant.Text
        Assert-True (-not (Test-WorkflowLint -WorkflowPath $workflowPath -LockPath $lockPath).Pass) ('workflow lint fails ' + $variant.Name)
    }
    $inlineValid = $originalWorkflow -replace '(?s)permissions:\s*\n\s*contents: read', 'permissions: {contents: read}'
    Write-Fake -Path $workflowPath -Content $inlineValid
    Assert-True ((Test-WorkflowLint -WorkflowPath $workflowPath -LockPath $lockPath).Pass) 'inline contents-read permissions pass'
    Write-Fake -Path $workflowPath -Content $originalWorkflow

    # --- ci.ps1 argument and offline status --------------------------------
    $invalid = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci.ps1') -Only nope 2> $null
    Assert-True ($LASTEXITCODE -eq 2) 'ci.ps1 rejects unknown -Only'
    $summaryText = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci.ps1') -Only audit,image -Offline -Json 2> $null
    Assert-True ($LASTEXITCODE -eq 0) 'ci.ps1 offline audit/image exits 0'
    $summary = ($summaryText -join "`n") | ConvertFrom-Json
    Assert-True ($summary.ok -eq $true) 'ci.ps1 offline JSON ok=true'
    Assert-True (@($summary.steps | Where-Object { $_.name -eq 'audit' -and $_.status -eq 'not_run' -and $_.detail -eq 'offline' }).Count -eq 1) 'audit reported not_run offline'
    Assert-True (@($summary.steps | Where-Object { $_.name -eq 'image' -and $_.status -eq 'not_run' -and $_.detail -eq 'offline' }).Count -eq 1) 'image reported not_run offline'

    $missingAudit = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci.ps1') -Only audit 2> $null
    Assert-True ($LASTEXITCODE -eq 1) 'missing audit input fails without -Offline'
    $missingImage = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci.ps1') -Only image 2> $null
    Assert-True ($LASTEXITCODE -eq 1) 'missing image input fails without -Offline'

    # --- Standalone helpers from another working directory -----------------
    $otherCwd = New-TempRoot
    Push-Location -LiteralPath $otherCwd
    try {
        foreach ($helper in @('workflow-lint.ps1', 'lockfile-check.ps1', 'secret-scan.ps1')) {
            $out = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot ('scripts/ci/' + $helper)) 2> $null
            Assert-True ($LASTEXITCODE -eq 0 -and (@($out) -join '').Trim() -eq 'OK') ($helper + ' runs standalone from another directory')
        }
        Write-Fake -Path (Join-Path $otherCwd 'relative-seed.txt') -Content $aws
        $relativeOut = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci/secret-scan.ps1') 'relative-seed.txt' 2> $null
        $relativeJoined = (@($relativeOut) -join "`n")
        Assert-True ($LASTEXITCODE -eq 1) 'relative explicit path resolves against current location'
        Assert-True ($relativeJoined -match 'relative-seed.txt:1:aws_access_key') 'relative path finding is path:line:pattern'
        Assert-True ($relativeJoined -notmatch [regex]::Escape($aws)) 'relative path finding never prints value'
        $scanOut = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci/secret-scan.ps1') $seedPath 2> $null
        $scanJoined = (@($scanOut) -join "`n")
        Assert-True ($LASTEXITCODE -eq 1) 'standalone secret scan rejects absolute seeded path'
        Assert-True ($scanJoined -match ':2:aws_access_key') 'standalone secret scan reports path and pattern'
        Assert-True ($scanJoined -notmatch [regex]::Escape($aws)) 'standalone secret scan never prints value'
    }
    finally {
        Pop-Location
        Remove-Item -LiteralPath $otherCwd -Recurse -Force -ErrorAction SilentlyContinue
    }
    $rootStandalone = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'scripts/ci/secret-scan.ps1') 2> $null
    Assert-True ($LASTEXITCODE -eq 0 -and (@($rootStandalone) -join '').Trim() -eq 'OK') 'secret-scan.ps1 runs standalone from repository root'

    # --- Network inspection ------------------------------------------------
    $ciSource = [System.IO.File]::ReadAllText((Join-Path $repoRoot 'scripts/ci.ps1'))
    Assert-True ($ciSource -notmatch 'Invoke-WebRequest|Invoke-RestMethod|curl ' -and $ciSource -notmatch 'HttpClient') 'deterministic steps contain no network calls'
}
finally {
    Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
    if ($null -ne $lockRoot -and (Test-Path -LiteralPath $lockRoot)) { Remove-Item -LiteralPath $lockRoot -Recurse -Force -ErrorAction SilentlyContinue }
    if ($null -ne $wfRoot -and (Test-Path -LiteralPath $wfRoot)) { Remove-Item -LiteralPath $wfRoot -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host ('TOTAL={0} PASSED={1} FAILED={2}' -f ($script:passed + $script:failed), $script:passed, $script:failed)
if ($script:failed -gt 0) { exit 1 }
exit 0
