[CmdletBinding()]
param(
    [string]$Root
)

$ErrorActionPreference = 'Stop'

$failures = New-Object System.Collections.Generic.List[string]

function Add-Failure {
    param([string]$Message)
    $script:failures.Add($Message) | Out-Null
}

# PowerShell 5.1 does not expose $PSScriptRoot while default parameter values are
# evaluated, so resolve the default here in the script body.
if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = Split-Path -Parent $PSScriptRoot
}

if ([string]::IsNullOrWhiteSpace($Root)) {
    Write-Host 'FAIL: Root path is empty.'
    exit 1
}

if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    Write-Host ('FAIL: Root does not exist: {0}' -f $Root)
    exit 1
}

$rootFull = [System.IO.Path]::GetFullPath($Root)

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

# Empty leaf directories created by this scaffold must not disappear.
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

$requiredIgnorePatterns = @(
    '.env',
    '.env.*',
    '!.env.example',
    'node_modules/',
    '.next/',
    '__pycache__/',
    '.venv/',
    'coverage/'
)

foreach ($relative in $requiredDirs) {
    $path = Join-Path $rootFull $relative
    if (-not (Test-Path -LiteralPath $path -PathType Container)) {
        Add-Failure ('Missing directory: {0}' -f $relative)
    }
}

foreach ($relative in $requiredFiles) {
    $path = Join-Path $rootFull $relative
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure ('Missing file: {0}' -f $relative)
    }
}

foreach ($relative in $leafDirs) {
    $path = Join-Path $rootFull $relative
    if (Test-Path -LiteralPath $path -PathType Container) {
        $files = @(Get-ChildItem -LiteralPath $path -File -Force -ErrorAction SilentlyContinue)
        if ($files.Count -eq 0) {
            Add-Failure ('Empty leaf directory has no .gitkeep or file: {0}' -f $relative)
        }
    }
}

$gitignorePath = Join-Path $rootFull '.gitignore'
if (Test-Path -LiteralPath $gitignorePath -PathType Leaf) {
    $lines = @(Get-Content -LiteralPath $gitignorePath -ErrorAction Stop | ForEach-Object { $_.Trim() })
    foreach ($pattern in $requiredIgnorePatterns) {
        if (-not ($lines -ccontains $pattern)) {
            Add-Failure ('.gitignore is missing required pattern: {0}' -f $pattern)
        }
    }
}

# Generated/ignored subtrees are pruned during traversal. They can legitimately
# contain dependency files, caches, and .env fixtures that are not project secrets.
$generatedDirNames = @(
    'node_modules',
    '.next',
    '.venv',
    '__pycache__',
    '.pytest_cache',
    '.ruff_cache',
    '.mypy_cache',
    'coverage',
    '.pnpm-store',
    'dist',
    'build',
    'out',
    'test-results',
    'playwright-report',
    '.turbo',
    '.cache'
)

$skippedGeneratedDirs = New-Object System.Collections.Generic.List[string]

function Get-ProjectChildItem {
    param([string]$Path)
    $items = New-Object System.Collections.Generic.List[System.IO.FileSystemInfo]
    $pending = New-Object System.Collections.Generic.Queue[string]
    $pending.Enqueue($Path)
    while ($pending.Count -gt 0) {
        $current = $pending.Dequeue()
        $children = @(Get-ChildItem -LiteralPath $current -Force -ErrorAction SilentlyContinue)
        foreach ($child in $children) {
            if ($child.PSIsContainer) {
                if ($script:generatedDirNames -contains $child.Name) {
                    $script:skippedGeneratedDirs.Add($child.FullName) | Out-Null
                    continue
                }
                $pending.Enqueue($child.FullName)
            }
            $items.Add($child) | Out-Null
        }
    }
    return $items
}

$allEntries = @(Get-ProjectChildItem -Path $rootFull)
$allFiles = @($allEntries | Where-Object { -not $_.PSIsContainer })

# Existence checks only: never open or print the contents of a secret-like file.
foreach ($file in $allFiles) {
    $name = $file.Name
    $extension = $file.Extension.ToLowerInvariant()
    $forbidden = $false
    if ($name -eq '.env') {
        $forbidden = $true
    }
    elseif ($name -like '.env.*' -and $name -ne '.env.example') {
        $forbidden = $true
    }
    elseif (@('.pem', '.key', '.pfx', '.p12') -contains $extension) {
        $forbidden = $true
    }
    elseif ($name -like 'id_rsa*') {
        $forbidden = $true
    }
    if ($forbidden) {
        Add-Failure ('Forbidden file present: {0}' -f $file.FullName.Substring($rootFull.Length).TrimStart('\', '/'))
    }
}

# Scan only text files created by this task. Planning documents and prompts are not
# created by the scaffold and may legitimately describe the markers as documentation.
$createdTextFiles = @(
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

# Markers are assembled at runtime so this verifier does not contain the literal strings.
$privateKeyMarkers = @(
    ('BEGIN ' + 'PRIVATE KEY'),
    ('BEGIN ' + 'RSA PRIVATE KEY'),
    ('BEGIN ' + 'OPENSSH PRIVATE KEY')
)

foreach ($relative in $createdTextFiles) {
    $path = Join-Path $rootFull $relative
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        continue
    }
    $content = Get-Content -LiteralPath $path -Raw -ErrorAction SilentlyContinue
    if ($null -eq $content) {
        continue
    }
    foreach ($marker in $privateKeyMarkers) {
        if ($content.Contains($marker)) {
            Add-Failure ('Private-key marker found in file: {0}' -f $relative)
            break
        }
    }
}

Write-Host ('Scaffold root: {0}' -f $rootFull)
Write-Host ('Required directories checked: {0}' -f $requiredDirs.Count)
Write-Host ('Required files checked: {0}' -f $requiredFiles.Count)
Write-Host ('Empty leaf directories checked: {0}' -f $leafDirs.Count)
Write-Host ('Created text files scanned: {0}' -f $createdTextFiles.Count)
Write-Host ('Generated subtrees skipped: {0}' -f $skippedGeneratedDirs.Count)

if ($failures.Count -gt 0) {
    Write-Host ('FAIL: {0} problem(s) found:' -f $failures.Count)
    foreach ($failure in $failures) {
        Write-Host ('  - {0}' -f $failure)
    }
    exit 1
}

Write-Host 'STRUCTURE OK'
exit 0
