# Value-free secret scan. Dot-source for functions; execute for CLI.
# Output findings are "path:line:patternName" only; never the matched text.

$script:SecretPatterns = @(
    @{ Name = 'private_key'; Regex = '-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----' },
    @{ Name = 'aws_access_key'; Regex = '\bAKIA[0-9A-Z]{16}\b' },
    @{ Name = 'github_token'; Regex = '\bgh[pousr]_[A-Za-z0-9]{20,}\b' },
    @{ Name = 'openai_key'; Regex = '\bsk-[A-Za-z0-9_-]{20,}\b' },
    @{ Name = 'anthropic_key'; Regex = '\bsk-ant-[A-Za-z0-9_-]{20,}\b' },
    @{ Name = 'google_api_key'; Regex = '\bAIza[0-9A-Za-z_-]{35}\b' },
    @{
        Name = 'generic_assignment'
        Regex = '(?i)\b(api[_-]?key|secret|token|password)\s*[:=]\s*[''"]?[A-Za-z0-9_\-]{16,}[''"]?'
    },
    @{
        Name = 'credentialed_url'
        Regex = '(redis|postgres(ql)?|mongodb(\+srv)?|mysql)://[^:\s/@]+:[^@\s/]+@'
    }
)

# Exact "path|patternName" entries only. No glob and no live-looking values.
$script:SecretAllowlist = @(
    '.env.example|generic_assignment',
    '.env.example|credentialed_url',
    '.env.example|openai_key',
    '.env.example|anthropic_key',
    'scripts/ci/tests.ps1|aws_access_key',
    'scripts/ci/tests.ps1|github_token',
    'scripts/ci/tests.ps1|private_key',
    'scripts/ci/tests.ps1|generic_assignment',
    'services/ai/evals/fixtures/harness/mock_fixtures.json|generic_assignment',
    'apps/web/src/server/ai/signer.test.ts|generic_assignment',
    'prompts/task-004.md|credentialed_url',
    'reports/implementation/T-004.md|credentialed_url',
    'services/ai/tests/test_internal_auth.py|generic_assignment',
    'services/ai/tests/test_prompt_assembly.py|generic_assignment'
)

function Get-ScannedFiles {
    param(
        [string]$Root,
        [string[]]$ExplicitPaths
    )
    $files = New-Object System.Collections.Generic.List[string]
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $tracked = @(& git -C $Root ls-files 2> $null)
    $ErrorActionPreference = $previousPreference
    if ($LASTEXITCODE -eq 0) {
        foreach ($item in $tracked) {
            if ([string]::IsNullOrWhiteSpace($item)) { continue }
            if ($item -match '(^|/)(node_modules|\.venv|\.git|dist|\.next|\.pytest_cache)/') { continue }
            $full = Join-Path $Root $item
            if (Test-Path -LiteralPath $full -PathType Leaf) { $files.Add($item) }
        }
    }
    foreach ($path in $ExplicitPaths) {
        if ([string]::IsNullOrWhiteSpace($path)) { continue }
        if ([System.IO.Path]::IsPathRooted($path)) {
            $files.Add($path)
        }
        else {
            $files.Add((Join-Path (Get-Location).Path $path))
        }
    }
    return @($files | Sort-Object -Unique)
}

function Test-SecretScan {
    param(
        [string]$Root = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
        [string[]]$Paths = @()
    )
    $findings = New-Object System.Collections.Generic.List[string]
    foreach ($relative in (Get-ScannedFiles -Root $Root -ExplicitPaths $Paths)) {
        if ($relative -match '(^|/)(node_modules|\.venv|\.git|dist|\.next|\.pytest_cache)/') { continue }
        $full = if ([System.IO.Path]::IsPathRooted($relative)) { $relative } else { Join-Path $Root $relative }
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) {
            $findings.Add(('E_SCAN_PATH:{0}' -f $relative))
            continue
        }
        $bytes = [System.IO.File]::ReadAllBytes($full)
        if ($bytes.Length -eq 0) { continue }
        $limit = [Math]::Min($bytes.Length, 8192)
        $isBinary = $false
        for ($i = 0; $i -lt $limit; $i++) {
            if ($bytes[$i] -eq 0) { $isBinary = $true; break }
        }
        if ($isBinary) { continue }
        $lines = [System.IO.File]::ReadAllLines($full)
        for ($index = 0; $index -lt $lines.Count; $index++) {
            $line = $lines[$index]
            foreach ($pattern in $script:SecretPatterns) {
                if ($line -notmatch $pattern.Regex) { continue }
                $key = ('{0}|{1}' -f $relative, $pattern.Name)
                if ($script:SecretAllowlist -contains $key) { continue }
                $findings.Add(('{0}:{1}:{2}' -f $relative, ($index + 1), $pattern.Name))
            }
        }
    }
    return [pscustomobject]@{
        Pass = @($findings).Count -eq 0
        Findings = @($findings | Sort-Object -Unique)
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    $result = Test-SecretScan -Root $repoRoot -Paths $args
    if ($result.Pass) { Write-Host 'OK'; exit 0 }
    foreach ($finding in $result.Findings) { Write-Host $finding }
    exit 1
}
