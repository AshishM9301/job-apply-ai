# ApplySmart local development helper (T-005).
# Windows PowerShell 5.1 compatible; no Bash, make, or .env file required.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('up', 'down', 'logs', 'status')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'

if ($null -eq (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host 'Docker is not available on PATH. Install Docker Desktop and retry.'
    exit 1
}

& docker compose version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'docker compose is unavailable. Enable the Compose plugin and retry.'
    exit 1
}

# Shell-only development defaults. No .env file is created and no secret is printed.
$env:APPLYSMART_APP_ENV = 'development'
$env:APPLYSMART_LOG_LEVEL = 'INFO'
$env:APPLYSMART_PUBLIC_ORIGIN = 'http://127.0.0.1:3000'
$env:APPLYSMART_RESULT_RETENTION = '30m'

switch ($Action) {
    'up' {
        & docker compose --profile mock up -d --build
        exit $LASTEXITCODE
    }
    'down' {
        # No named data volumes exist; --volumes only removes anonymous containers' volumes.
        & docker compose --profile mock down --volumes --remove-orphans
        exit $LASTEXITCODE
    }
    'logs' {
        & docker compose --profile mock logs --no-color
        exit $LASTEXITCODE
    }
    'status' {
        & docker compose --profile mock ps
        exit $LASTEXITCODE
    }
}
