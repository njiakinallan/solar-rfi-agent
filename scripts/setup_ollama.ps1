<#
.SYNOPSIS
  Verify the local Ollama installation and guide the user through any missing step.
.DESCRIPTION
  Ollama is free, open-source software that runs language models on this computer.
  This script never installs anything silently and never uses Ollama cloud models.
  Exit code 0 = Ollama is running and the model is available; 1 = action required.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup_ollama.ps1
  powershell -ExecutionPolicy Bypass -File scripts\setup_ollama.ps1 -Model qwen2.5:3b -CheckOnly
#>
param(
    [string]$Model = "llama3.2",
    [switch]$CheckOnly
)
$Base = "http://localhost:11434"

function Write-Ok([string]$m) { Write-Host "    [OK] $m" -ForegroundColor Green }
function Write-Note([string]$m) { Write-Host "    [!]  $m" -ForegroundColor Yellow }

if ($Model -match "cloud") {
    Write-Note "'$Model' is an Ollama cloud model. This project only allows LOCAL models (no cloud inference)."
    exit 1
}

# 1. Is Ollama installed?
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    $default = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $default) { $ollama = Get-Item $default }
}
if (-not $ollama) {
    Write-Note "Ollama is not installed."
    Write-Host @"
    How to install (free, no account or payment required):
      1. Download the Windows installer from https://ollama.com/download/windows
         (or run:  winget install --id Ollama.Ollama -e)
      2. Run the installer and keep the default options.
      3. Open a NEW PowerShell window and check:  ollama --version
      4. Download the local model:  powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
    You do NOT need to sign in to Ollama. Signing in is only required for cloud models,
    which this project does not use.
"@
    exit 1
}
$ollamaPath = if ($ollama.Source) { $ollama.Source } else { $ollama.FullName }
$version = & $ollamaPath --version 2>$null
Write-Ok "Ollama installed: $version"

# 2. Warn if OLLAMA_HOST points somewhere other than this computer.
if ($env:OLLAMA_HOST -and $env:OLLAMA_HOST -notmatch "^(https?://)?(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?/?$") {
    Write-Note "OLLAMA_HOST is set to '$($env:OLLAMA_HOST)'. The app only connects to $Base."
}

# 3. Is the local server running?
function Test-OllamaServer {
    try { Invoke-RestMethod -Uri "$Base/api/version" -TimeoutSec 3 | Out-Null; return $true } catch { return $false }
}
if (-not (Test-OllamaServer)) {
    if ($CheckOnly) {
        Write-Note "Ollama is installed but the server is not running. Start it with:  ollama serve"
        Write-Note "(scripts\run_app.ps1 starts it automatically)"
        exit 1
    }
    Write-Host "    Starting the local Ollama server ..."
    Start-Process -FilePath $ollamaPath -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 20 -and -not (Test-OllamaServer); $i++) { Start-Sleep -Milliseconds 500 }
    if (-not (Test-OllamaServer)) { Write-Note "Could not start 'ollama serve'. Start it manually and retry."; exit 1 }
}
Write-Ok "Ollama server reachable at $Base"

# 4. Is the model available locally?
$tags = Invoke-RestMethod -Uri "$Base/api/tags" -TimeoutSec 5
$local = @($tags.models | Where-Object { -not $_.remote_host -and $_.name -notmatch "cloud" } | ForEach-Object { $_.name })
$wanted = if ($Model -match ":") { $Model } else { "$($Model):latest" }
if ($local -contains $Model -or $local -contains $wanted) {
    Write-Ok "Local model '$Model' is available"
    Write-Host "    Local models: $($local -join ', ')"
    exit 0
}
Write-Note "Local model '$Model' is not downloaded yet."
Write-Host "    Download it (free, ~2 GB for llama3.2):  powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1 -Model $Model"
if ($local.Count -gt 0) { Write-Host "    Already installed: $($local -join ', ')  (select one in the app sidebar or set OLLAMA_MODEL in .env)" }
exit 1
