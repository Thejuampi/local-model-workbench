#Requires -Version 7
param(
    [Parameter(Mandatory)][string]$Engine,
    [Parameter(Mandatory)][string]$Kernels,
    [Parameter(Mandatory)][string]$Model,
    [string]$Draft,
    [ValidateRange(1024, 1048576)][int]$Context = 262144,
    [string]$ModelConfig = (Join-Path $env:APPDATA 'Code\User\chatLanguageModels.json'),
    [string]$Python = 'python',
    [string]$PromptCacheDirectory = $env:IE_DISK_CACHE
)

$ErrorActionPreference = 'Stop'
$enginePath = (Resolve-Path -LiteralPath $Engine).Path
$kernelPath = (Resolve-Path -LiteralPath $Kernels).Path
$modelPath = (Resolve-Path -LiteralPath $Model).Path
$configPath = (Resolve-Path -LiteralPath $ModelConfig).Path
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
$proxyScript = Join-Path $PSScriptRoot 'compact-tool-proxy.py'
$runtime = Split-Path $enginePath -Parent

if (Get-NetTCPConnection -State Listen -LocalPort 8090,8091 -ErrorAction SilentlyContinue) {
    throw 'Ports 8090 and 8091 must be free before starting this instance.'
}

$env:IE_INK_GLOB_KV = 'q4rot'
$env:IE_CACHE_CKPT = '2'
$env:IE_CACHE_EVERY = '0'
if ($PromptCacheDirectory) {
    $env:IE_DISK_CACHE = (New-Item -ItemType Directory -Force -Path $PromptCacheDirectory).FullName
    if (!$env:IE_DISK_CACHE_GB) { $env:IE_DISK_CACHE_GB = '8' }
    if (!$env:IE_DISK_RAM_GB) { $env:IE_DISK_RAM_GB = '0' }
    if (!$env:IE_DISK_PINNED_GB) { $env:IE_DISK_PINNED_GB = '0.125' }
    if (!$env:IE_DISK_QUEUE_GB) { $env:IE_DISK_QUEUE_GB = '0.125' }
}
$serverArgs = @(
    $modelPath, '--backend', 'gpu', '--hsaco', $kernelPath,
    '--host', '127.0.0.1', '--port', '8090', '--ctx', $Context,
    '--name', 'inkling-2-mini', '--chunk', '512',
    '--think-temp', '1.0', '--top-k', '20', '--dry-multiplier', '0.8',
    '--dry-base', '1.75', '--dry-allowed-length', '24', '--tool-temp', '0',
    '--effort', 'high'
)
if ($Draft) {
    $draftPath = (Resolve-Path -LiteralPath $Draft).Path
    $env:IE_DS_SPLIT = '1'
    $env:IE_DS_SHORTLIST = '1'
    $env:IE_DS_GLOB_WIN = '8192'
    $env:IE_DS_ROPE_OTF = '1'
    # Leave room for the long-context KV cache on the 16 GiB 9070 XT.
    $env:IE_INKLING_Q8_REPACK = '0'
    $serverArgs += @('--dspark', $draftPath, '--draft', '5', '--draft-pmin', '0.6')
}

$logs = Join-Path (Split-Path $PSScriptRoot -Parent) 'work'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$relay = $null
Push-Location $runtime
try {
    $relayStart = @{
        FilePath = $pythonPath
        ArgumentList = ('-B "{0}" "{1}"' -f $proxyScript, $configPath)
        WindowStyle = 'Hidden'
        PassThru = $true
        RedirectStandardOutput = (Join-Path $logs 'compact-relay.log')
        RedirectStandardError = (Join-Path $logs 'compact-relay.stderr.log')
    }
    $relay = Start-Process @relayStart
    $ready = $false
    for ($attempt = 0; $attempt -lt 30 -and !$relay.HasExited; $attempt++) {
        try {
            $ready = (Invoke-RestMethod 'http://127.0.0.1:8091/health' -TimeoutSec 1).service -ceq 'inkling-compact-tools'
            if ($ready) { break }
        } catch {
            Start-Sleep -Milliseconds 200
        }
    }
    if (!$ready) { throw "The compact relay did not start. See $logs." }

    & $enginePath @serverArgs
    exit $LASTEXITCODE
} finally {
    if ($relay -and !$relay.HasExited) { Stop-Process -Id $relay.Id -ErrorAction SilentlyContinue }
    Pop-Location
}
