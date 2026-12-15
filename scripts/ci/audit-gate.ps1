# Dependency/image gate decision logic. Fixture-testable; no scanner invocation.

function Read-JsonFile {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return $null
    }
    try {
        $raw = [System.IO.File]::ReadAllText($Path)
        if ([string]::IsNullOrWhiteSpace($raw)) { return $null }
        return ($raw | ConvertFrom-Json)
    }
    catch {
        return $null
    }
}

function Test-PnpmAudit {
    param([string]$Path)
    $data = Read-JsonFile -Path $Path
    if ($null -eq $data -or $null -eq $data.advisories) {
        return [pscustomobject]@{ Pass = $false; Code = 'E_AUDIT_INVALID'; High = 0; Critical = 0 }
    }
    $high = 0
    $critical = 0
    foreach ($property in $data.advisories.PSObject.Properties) {
        $severity = [string]$property.Value.severity
        if ($severity -eq 'high') { $high++ }
        elseif ($severity -eq 'critical') { $critical++ }
    }
    $pass = ($high -eq 0 -and $critical -eq 0)
    $code = 'OK'
    if (-not $pass) { $code = 'E_AUDIT_FINDINGS' }
    return [pscustomobject]@{
        Pass = $pass
        Code = $code
        High = $high
        Critical = $critical
    }
}

function Test-PipAudit {
    param([string]$Path)
    $data = Read-JsonFile -Path $Path
    if ($null -eq $data -or $null -eq $data.dependencies) {
        return [pscustomobject]@{ Pass = $false; Code = 'E_AUDIT_INVALID'; Vulnerabilities = 0; Packages = @() }
    }
    $count = 0
    $packages = New-Object System.Collections.Generic.List[string]
    foreach ($dependency in $data.dependencies) {
        if ($null -eq $dependency.vulns) { continue }
        foreach ($vuln in $dependency.vulns) {
            $count++
            $packages.Add([string]$dependency.name)
        }
    }
    $pass = ($count -eq 0)
    $code = 'OK'
    if (-not $pass) { $code = 'E_AUDIT_FINDINGS' }
    return [pscustomobject]@{
        Pass = $pass
        Code = $code
        Vulnerabilities = $count
        Packages = @($packages | Sort-Object -Unique)
    }
}

function Test-TrivyReport {
    param([string]$Path)
    $data = Read-JsonFile -Path $Path
    if ($null -eq $data -or $null -eq $data.Results) {
        return [pscustomobject]@{ Pass = $false; Code = 'E_IMAGE_INVALID'; High = 0; Critical = 0 }
    }
    $high = 0
    $critical = 0
    foreach ($result in $data.Results) {
        if ($null -eq $result.Vulnerabilities) { continue }
        foreach ($vuln in $result.Vulnerabilities) {
            $severity = [string]$vuln.Severity
            if ($severity -eq 'HIGH') { $high++ }
            elseif ($severity -eq 'CRITICAL') { $critical++ }
        }
    }
    $pass = ($high -eq 0 -and $critical -eq 0)
    $code = 'OK'
    if (-not $pass) { $code = 'E_IMAGE_FINDINGS' }
    return [pscustomobject]@{
        Pass = $pass
        Code = $code
        High = $high
        Critical = $critical
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $pass = $true
    if ($args.Count -gt 0) {
        $kind = $args[0]
        $path = if ($args.Count -gt 1) { $args[1] } else { '' }
        if ($kind -eq 'pnpm') { $result = Test-PnpmAudit -Path $path }
        elseif ($kind -eq 'pip') { $result = Test-PipAudit -Path $path }
        elseif ($kind -eq 'image') { $result = Test-TrivyReport -Path $path }
        else { $result = [pscustomobject]@{ Pass = $false; Code = 'E_AUDIT_ARGS' } }
        Write-Host $result.Code
        if (-not $result.Pass) { $pass = $false }
    }
    else { $pass = $false }
    if ($pass) { exit 0 }
    exit 1
}
