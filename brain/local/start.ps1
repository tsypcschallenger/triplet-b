param([switch] $CopyCallerKey)

$ErrorActionPreference = 'Stop'
$brainDir = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $brainDir '.env.civis-local'
$composeFile = Join-Path $PSScriptRoot 'compose.yml'

$names = @(
    'BRAIN_SCENARIO_KEY', 'TWIN_HMAC_SECRET', 'TWIN_API_KEY',
    'TWIN_OPERATOR_KEY', 'TWIN_BRAIN_API_KEY', 'TWIN_GUARDIAN_API_KEY', 'TWIN_TOOLS_API_KEY',
    'GUARDIAN_EVENT_HMAC_KEY', 'GUARDIAN_DIAGNOSTIC_JWT_KEY'
)
$existing = if (Test-Path -LiteralPath $envFile) {
    Get-Content -LiteralPath $envFile | ForEach-Object { ($_ -split '=', 2)[0] }
}
$missing = @($names | Where-Object { $_ -notin $existing })
if ($missing.Count -gt 0) {
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $entries = foreach ($name in $missing) {
            $bytes = New-Object byte[] 32
            $generator.GetBytes($bytes)
            "$name=$([BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant())"
        }
        $entries | Add-Content -LiteralPath $envFile -Encoding ascii
    } finally {
        $generator.Dispose()
    }
}

if ($CopyCallerKey) {
    $entry = Get-Content -LiteralPath $envFile | Where-Object { $_.StartsWith('BRAIN_SCENARIO_KEY=') }
    if (-not $entry) { throw 'The local environment file has no Brain caller key.' }
    ($entry -split '=', 2)[1] | Set-Clipboard
    Write-Output 'Brain caller key copied to the clipboard.'
    return
}

docker compose --env-file $envFile -f $composeFile up --build --detach --wait --wait-timeout 90
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Output 'CIVIS Incident Desk http://127.0.0.1:8002/phase2'
Write-Output 'Twin City Viewer http://127.0.0.1:8080'
