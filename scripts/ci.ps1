# Provider-neutral CI entry point. Deterministic, value-free, offline-capable.
[CmdletBinding()]
param(
    [switch]$Offline,
    [string[]]$Only = @(),
    [string]$AuditPnpm,
    [string]$AuditPip,
    [string]$ImageReport,
    [switch]$Json,
    [switch]$KeepGoing
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'ci/secret-scan.ps1')
. (Join-Path $PSScriptRoot 'ci/audit-gate.ps1')
. (Join-Path $PSScriptRoot 'ci/lockfile-check.ps1')
. (Join-Path $PSScriptRoot 'ci/workflow-lint.ps1')
$script:canonical = @(
    'structure', 'contracts', 'web', 'ai', 'evals', 'secrets', 'lockfile', 'audit', 'image'
)

# -File argument passing may deliver "a,b" as one string; normalize commas.
$expandedOnly = New-Object System.Collections.Generic.List[string]
foreach ($item in $Only) {
    foreach ($part in ([string]$item).Split(',')) {
        if (-not [string]::IsNullOrWhiteSpace($part)) { $expandedOnly.Add($part.Trim()) }
    }
}
$Only = @($expandedOnly)
foreach ($name in $Only) {
    if ($script:canonical -notcontains $name) {
        Write-Host 'E_INVALID_ARGS'
        exit 2
    }
}
$selected = @()
if ($Only.Count -gt 0) {
    foreach ($name in $script:canonical) {
        if ($Only -contains $name) { $selected += $name }
    }
}
else {
    $selected = @($script:canonical)
}

function Invoke-Gate {
    param(
        [string]$Executable,
        [string[]]$Arguments,
        [string]$WorkingDirectory
    )
    $stdout = [System.IO.Path]::GetTempFileName()
    $stderr = [System.IO.Path]::GetTempFileName()
    $previous = Get-Location
    $previousPreference = $ErrorActionPreference
    $code = 1
    try {
        Set-Location -LiteralPath $WorkingDirectory
        $ErrorActionPreference = 'Continue'
        & $Executable @Arguments > $stdout 2> $stderr
        $code = $LASTEXITCODE
    }
    catch {
        $code = 1
    }
    finally {
        Set-Location -LiteralPath $previous
        $ErrorActionPreference = $previousPreference
        Remove-Item -LiteralPath $stdout -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $stderr -Force -ErrorAction SilentlyContinue
    }
    return $code
}

function Add-Step {
    param(
        [string]$Name,
        [string]$Status,
        [int]$ExitCode,
        [string]$Detail
    )
    $script:steps.Add([pscustomobject]@{
        name = $Name
        status = $Status
        exitCode = $ExitCode
        detail = $Detail
    }) | Out-Null
}

$script:steps = New-Object System.Collections.Generic.List[object]
$failed = $false

# Local prerequisites: absence is an argument/environment error, not a gate failure.
$pnpmCommand = Get-Command pnpm -ErrorAction SilentlyContinue
if ($null -eq $pnpmCommand) {
    Write-Host 'E_MISSING_PREREQUISITE'
    exit 2
}
if ($selected -contains 'ai' -or $selected -contains 'evals') {
    $image = & docker image inspect applysmart-ai:test --format '{{.Id}}' 2> $null
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace([string]$image)) {
        Write-Host 'E_MISSING_PREREQUISITE'
        exit 2
    }
}

function Complete-AndExit {
    $ok = (-not $failed)
    if ($Json) {
        $stepArray = @($script:steps | ForEach-Object { $_ })
        $payload = [ordered]@{
            steps = $stepArray
            ok = [bool]$ok
        }
        Write-Host (($payload | ConvertTo-Json -Depth 6))
    }
    else {
        foreach ($step in $script:steps) {
            Write-Host ('{0}={1} detail={2}' -f $step.name, $step.status, $step.detail)
        }
        Write-Host ('ok={0}' -f $ok)
    }
    if ($ok) { exit 0 }
    exit 1
}

foreach ($name in $selected) {
    if ($failed -and -not $KeepGoing) { break }

    if (($name -eq 'audit' -or $name -eq 'image') -and $Offline) {
        Add-Step -Name $name -Status 'not_run' -ExitCode 0 -Detail 'offline'
        continue
    }

    $code = 0
    $detail = 'OK'
    switch ($name) {
        'structure' {
            $code = Invoke-Gate -Executable 'powershell' -Arguments @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                (Join-Path $PSScriptRoot 'verify-structure.ps1')
            ) -WorkingDirectory $repoRoot
        }
        'contracts' {
            $code = Invoke-Gate -Executable 'powershell' -Arguments @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                (Join-Path $PSScriptRoot 'generate-contracts.ps1'), '-Check'
            ) -WorkingDirectory $repoRoot
        }
        'web' {
            foreach ($task in @('lint', 'typecheck', 'test', 'build')) {
                $code = Invoke-Gate -Executable 'pnpm' -Arguments @(
                    '--filter', '@applysmart/web', $task
                ) -WorkingDirectory $repoRoot
                if ($code -ne 0) { break }
            }
        }
        'ai' {
            $pytest = '/app/.venv/bin/pytest'
            $ruff = '/app/.venv/bin/ruff'
            $mypy = '/app/.venv/bin/mypy'
            $common = @(
                'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai',
                '-e', 'PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals',
                'applysmart-ai:test'
            )
            $code = Invoke-Gate -Executable 'docker' -Arguments ($common + @(
                'sh', '-c', "$ruff check --no-cache src evals; $mypy --cache-dir=/tmp/mypy-cache src evals"
            )) -WorkingDirectory $repoRoot
            $serviceCommon = @(
                'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai',
                '-e', 'PYTHONPATH=/repo/services/ai/src', 'applysmart-ai:test'
            )
            if ($code -eq 0) {
                $code = Invoke-Gate -Executable 'docker' -Arguments ($serviceCommon + @(
                    $pytest, '-q', '-p', 'no:cacheprovider'
                )) -WorkingDirectory $repoRoot
            }
            if ($code -eq 0) {
                $code = Invoke-Gate -Executable 'docker' -Arguments ($common + @(
                    $pytest, '-q', '-p', 'no:cacheprovider'
                )) -WorkingDirectory $repoRoot
            }
        }
        'evals' {
            $python = '/app/.venv/bin/python'
            $common = @(
                'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai/evals',
                '-e', 'PYTHONPATH=/repo/services/ai/evals', 'applysmart-ai:test'
            )
            $code = Invoke-Gate -Executable 'docker' -Arguments ($common + @(
                $python, '-m', 'datasets.validate'
            )) -WorkingDirectory $repoRoot
            if ($code -eq 0) {
                $code = Invoke-Gate -Executable 'docker' -Arguments @(
                    'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai/evals',
                    '-e', 'PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals',
                    'applysmart-ai:test', $python, '-m', 'suites.workflow.run',
                    '--scenarios', 'fixtures/workflow', '--json'
                ) -WorkingDirectory $repoRoot
            }
            if ($code -eq 0) {
                $code = Invoke-Gate -Executable 'docker' -Arguments @(
                    'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai/evals',
                    '-e', 'PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals',
                    'applysmart-ai:test', $python, '-m', 'suites.adversarial.run', '--json'
                ) -WorkingDirectory $repoRoot
            }
            if ($code -eq 0) {
                $code = Invoke-Gate -Executable 'docker' -Arguments @(
                    'run', '--rm', '-v', "${repoRoot}:/repo:ro", '-w', '/repo/services/ai/evals',
                    '-e', 'PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals',
                    'applysmart-ai:test', $python, '-m', 'suites.e2e.run',
                    '--scenarios', 'fixtures/e2e', '--json'
                ) -WorkingDirectory $repoRoot
            }
        }
        'secrets' {
            $result = Test-SecretScan -Root $repoRoot
            if ($result.Pass) { $code = 0 } else { $code = 1; $detail = 'E_SECRETS_FOUND' }
        }
        'lockfile' {
            $result = Test-Lockfiles -Root $repoRoot
            if ($result.Pass) { $code = 0 } else { $code = 1; $detail = 'E_LOCK_MISMATCH' }
        }
        'audit' {
            if ([string]::IsNullOrWhiteSpace($AuditPnpm) -or [string]::IsNullOrWhiteSpace($AuditPip)) {
                $code = 1
                $detail = 'E_MISSING_AUDIT_INPUT'
            }
            else {
                $pnpmResult = Test-PnpmAudit -Path $AuditPnpm
                $pipResult = Test-PipAudit -Path $AuditPip
                if ($pnpmResult.Pass -and $pipResult.Pass) { $code = 0 }
                else { $code = 1; $detail = 'E_AUDIT_FINDINGS' }
            }
        }
        'image' {
            if ([string]::IsNullOrWhiteSpace($ImageReport)) {
                $code = 1
                $detail = 'E_MISSING_IMAGE_INPUT'
            }
            else {
                $result = Test-TrivyReport -Path $ImageReport
                if ($result.Pass) { $code = 0 } else { $code = 1; $detail = 'E_IMAGE_FINDINGS' }
            }
        }
    }

    if ($code -eq 0) {
        Add-Step -Name $name -Status 'pass' -ExitCode 0 -Detail $detail
    }
    else {
        Add-Step -Name $name -Status 'fail' -ExitCode $code -Detail $detail
        $failed = $true
    }
}

Complete-AndExit
