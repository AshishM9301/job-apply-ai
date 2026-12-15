# Lockfile consistency check. Read-only; never resolves or modifies a lockfile.

function Get-LockSpecifier {
    param(
        [string[]]$Lines,
        [string]$Importer,
        [string]$Name
    )
    $header = if ($Importer -eq '.') { '  .:' } else { ('  {0}:' -f $Importer) }
    $start = -1
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -eq $header) { $start = $i; break }
    }
    if ($start -lt 0) { return $null }
    $end = $Lines.Count
    for ($i = $start + 1; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -match '^  [^ ].*:$') { $end = $i; break }
    }
    $plain = ('      {0}:' -f $Name)
    $quoted = ("      '{0}':" -f $Name)
    for ($i = $start + 1; $i -lt $end; $i++) {
        if ($Lines[$i] -eq $plain -or $Lines[$i] -eq $quoted) {
            $limit = [Math]::Min($i + 3, $end)
            for ($j = $i + 1; $j -lt $limit; $j++) {
                if ($Lines[$j] -match '^\s+specifier:\s*(.+)$') { return $Matches[1].Trim() }
            }
        }
    }
    return $null
}

function Test-Lockfiles {
    param([string]$Root = (Split-Path -Parent $PSScriptRoot))
    $mismatches = New-Object System.Collections.Generic.List[string]
    $required = @(
        'pnpm-lock.yaml',
        'services/ai/uv.lock',
        'apps/web/Dockerfile',
        'services/ai/Dockerfile',
        'package.json',
        'apps/web/package.json'
    )
    foreach ($relative in $required) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $relative) -PathType Leaf)) {
            $mismatches.Add('E_LOCK_MISSING_FILE')
        }
    }
    if (@($mismatches).Count -gt 0) {
        return [pscustomobject]@{ Pass = $false; Mismatches = @($mismatches | Sort-Object -Unique) }
    }

    $lockPath = Join-Path $Root 'pnpm-lock.yaml'
    $lines = @([System.IO.File]::ReadAllLines($lockPath))
    $hasVersion = $false
    foreach ($line in $lines) {
        if ($line -match '^lockfileVersion:') { $hasVersion = $true; break }
    }
    if (-not $hasVersion) { $mismatches.Add('E_LOCK_VERSION') }

    $rootManifest = Get-Content -LiteralPath (Join-Path $Root 'package.json') -Raw | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace([string]$rootManifest.packageManager)) {
        $mismatches.Add('E_LOCK_PACKAGE_MANAGER')
    }

    foreach ($dockerfile in @('apps/web/Dockerfile', 'services/ai/Dockerfile')) {
        $text = [System.IO.File]::ReadAllText((Join-Path $Root $dockerfile))
        if ($text -notmatch '@sha256:') { $mismatches.Add('E_IMAGE_NOT_PINNED') }
    }

    $manifests = @(
        @{ Importer = '.'; Path = 'package.json' },
        @{ Importer = 'apps/web'; Path = 'apps/web/package.json' }
    )
    foreach ($manifest in $manifests) {
        $data = Get-Content -LiteralPath (Join-Path $Root $manifest.Path) -Raw | ConvertFrom-Json
        foreach ($section in @('dependencies', 'devDependencies')) {
            $property = $data.PSObject.Properties[$section]
            if ($null -eq $property) { continue }
            foreach ($dependency in $property.Value.PSObject.Properties) {
                $expectedSpecifier = [string]$dependency.Value
                $actualSpecifier = Get-LockSpecifier -Lines $lines -Importer $manifest.Importer -Name $dependency.Name
                if ($null -eq $actualSpecifier -or $actualSpecifier -ne $expectedSpecifier) {
                    $mismatches.Add('E_LOCK_MISMATCH')
                }
            }
        }
    }
    return [pscustomobject]@{
        Pass = (@($mismatches).Count -eq 0)
        Mismatches = @($mismatches | Sort-Object -Unique)
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    $result = Test-Lockfiles -Root $root
    if ($result.Pass) { Write-Host 'OK'; exit 0 }
    foreach ($code in $result.Mismatches) { Write-Host $code }
    exit 1
}
