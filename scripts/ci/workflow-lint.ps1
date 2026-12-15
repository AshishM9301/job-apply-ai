# Deterministic structural lint for the CI workflow. Text-only, not a YAML parse.

function Test-WorkflowLint {
    param(
        [string]$WorkflowPath,
        [string]$LockPath
    )
    $failures = New-Object System.Collections.Generic.List[string]
    if (-not (Test-Path -LiteralPath $WorkflowPath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $LockPath -PathType Leaf)) {
        $failures.Add('E_WORKFLOW_MISSING')
        return [pscustomobject]@{ Pass = $false; Failures = @($failures) }
    }
    $lines = @([System.IO.File]::ReadAllLines($WorkflowPath))
    $text = [string]::Join("`n", $lines)

    foreach ($required in @('name:', 'on:', 'jobs:')) {
        $found = $false
        foreach ($line in $lines) {
            if ($line.StartsWith($required)) { $found = $true; break }
        }
        if (-not $found) { $failures.Add('E_WORKFLOW_HEADER') }
    }
    if ($text -match "`t") { $failures.Add('E_WORKFLOW_TABS') }
    if ($text -match 'pull_request_target') { $failures.Add('E_WORKFLOW_EVENT') }
    if ($text -match 'continue-on-error:\s*true' -or $text -match '\|\|\s*true') {
        $failures.Add('E_WORKFLOW_GATE_MASK')
    }
    if ($text -match 'write-all|contents:\s*write|actions:\s*write|packages:\s*write') {
        $failures.Add('E_WORKFLOW_PERMISSIONS')
    }
    if ($text -match '\$\{\{\s*secrets\.' -or $text -match '\$\{\{\s*github\.event\.') {
        $failures.Add('E_WORKFLOW_INTERPOLATION')
    }

    $permissions = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*permissions:') {
            $permissions = $true
            if ($line -match 'write-all|contents:\s*write|actions:\s*write|packages:\s*write') {
                $failures.Add('E_WORKFLOW_PERMISSIONS')
            }
        }
    }
    if (-not $permissions) { $failures.Add('E_WORKFLOW_PERMISSIONS') }

    $lock = Get-Content -LiteralPath $LockPath -Raw | ConvertFrom-Json
    $used = New-Object System.Collections.Generic.List[string]
    foreach ($line in $lines) {
        if ($line -notmatch 'uses:\s*([^\s]+)') { continue }
        $reference = $Matches[1]
        $parts = $reference.Split('@')
        if ($parts.Count -ne 2) {
            $failures.Add('E_WORKFLOW_ACTION_REF')
            continue
        }
        $actionName = $parts[0]
        $ref = $parts[1]
        $property = $lock.PSObject.Properties[$actionName]
        if ($null -eq $property -or [string]$property.Value -ne $ref) {
            $failures.Add('E_WORKFLOW_ACTION_REF')
        }
        $used.Add($actionName)
    }
    foreach ($property in $lock.PSObject.Properties) {
        if ($used -notcontains $property.Name) { $failures.Add('E_WORKFLOW_ACTION_UNUSED') }
    }

    $jobStarts = New-Object System.Collections.Generic.List[int]
    $inJobs = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^jobs:') { $inJobs = $true; continue }
        if ($inJobs -and $lines[$i] -match '^  [A-Za-z0-9_-]+:\s*$') {
            $jobStarts.Add($i)
        }
    }
    for ($j = 0; $j -lt $jobStarts.Count; $j++) {
        $start = $jobStarts[$j]
        $end = if ($j + 1 -lt $jobStarts.Count) { $jobStarts[$j + 1] } else { $lines.Count }
        $hasTimeout = $false
        for ($i = $start; $i -lt $end; $i++) {
            if ($lines[$i] -match 'timeout-minutes:') { $hasTimeout = $true; break }
        }
        if (-not $hasTimeout) { $failures.Add('E_WORKFLOW_TIMEOUT') }
    }

    return [pscustomobject]@{
        Pass = (@($failures).Count -eq 0)
        Failures = @($failures | Sort-Object -Unique)
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $root = Split-Path -Parent $PSScriptRoot
    $workflow = Join-Path (Split-Path -Parent $root) '.github/workflows/ci.yml'
    $lock = Join-Path $root 'actions.lock.json'
    $result = Test-WorkflowLint -WorkflowPath $workflow -LockPath $lock
    if ($result.Pass) { Write-Host 'OK'; exit 0 }
    foreach ($code in $result.Failures) { Write-Host $code }
    exit 1
}
