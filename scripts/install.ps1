<#
.SYNOPSIS
  Solar RFI Agent - one-step Windows installer.
.DESCRIPTION
  1. Verifies Python 3.11+ is installed.
  2. Creates the virtual environment (.venv).
  3. Installs the free/open-source Python dependencies.
  4. Checks whether Ollama is installed and running.
  5. Checks whether the selected local model is available.
  Nothing paid or cloud-based is installed. Missing components are reported with instructions.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Model qwen2.5:3b
#>
param(
    [string]$Model = "llama3.2",
    [switch]$SkipEmbeddingDownload
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$m) { Write-Host ""; Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok([string]$m) { Write-Host "    [OK] $m" -ForegroundColor Green }
function Write-Note([string]$m) { Write-Host "    [!]  $m" -ForegroundColor Yellow }

# ---------------------------------------------------------------- Python
Write-Step "Checking Python (3.11 or newer)"
$pyExe = $null
$pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in @("3.14", "3.13", "3.12", "3.11", "3.15")) {
        $null = & py "-$v" -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) { $pyExe = "py"; $pyArgs = @("-$v"); break }
    }
}
if (-not $pyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $ok = & python -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
    if ($ok -eq "True") { $pyExe = "python" }
}
if (-not $pyExe) {
    Write-Note "Python 3.11+ was not found."
    Write-Host "    Install it free from https://www.python.org/downloads/windows/"
    Write-Host "    (tick 'Add python.exe to PATH'), then run this script again."
    exit 1
}
$version = & $pyExe @pyArgs -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
Write-Ok "Python $version ($pyExe $($pyArgs -join ' '))"

# ---------------------------------------------------------------- venv
Write-Step "Creating virtual environment (.venv)"
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $venvPy) {
    Write-Ok "Virtual environment already exists"
} else {
    & $pyExe @pyArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    Write-Ok "Created .venv"
}

# ---------------------------------------------------------------- dependencies
Write-Step "Installing Python dependencies (free and open source; first run downloads ~1 GB incl. CPU PyTorch)"
$depArgs = @("scripts\install_dependencies.py")
if ($SkipEmbeddingDownload) { $depArgs += "--skip-embedding-model" }
& $venvPy @depArgs
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed - see the messages above." }

# ---------------------------------------------------------------- Ollama
Write-Step "Checking Ollama (local LLM runtime)"
& (Join-Path $PSScriptRoot "setup_ollama.ps1") -Model $Model -CheckOnly
$ollamaOk = $LASTEXITCODE -eq 0

# ---------------------------------------------------------------- summary
Write-Step "Summary"
Write-Ok "Python environment ready: $venvPy"
if ($ollamaOk) {
    Write-Ok "Ollama and model '$Model' are ready"
} else {
    Write-Note "Ollama or the model is not ready yet - follow the instructions above."
    Write-Note "The app still starts; without the LLM it produces evidence summaries only."
}
Write-Host ""
Write-Host "Optional: load the synthetic demo data:  .venv\Scripts\python.exe scripts\load_demo_data.py"
Write-Host "Start the application:                   powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1"
Write-Host "  (or double-click start_app.bat)"
