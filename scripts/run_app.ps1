<#
.SYNOPSIS
  Start the complete Solar RFI Agent: local Ollama server + Streamlit app (http://localhost:8501).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1
  powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1 -LoadDemo -Port 8502
#>
param(
    [int]$Port = 8501,
    [switch]$LoadDemo
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    Write-Host "The virtual environment is missing. Run the installer first:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\install.ps1"
    exit 1
}

$model = "llama3.2"
if (Test-Path ".env") {
    $line = Select-String -Path ".env" -Pattern "^\s*OLLAMA_MODEL\s*=\s*(.+)$" | Select-Object -First 1
    if ($line) { $model = $line.Matches[0].Groups[1].Value.Trim() }
}

Write-Host "==> Checking the local Ollama server" -ForegroundColor Cyan
& (Join-Path $PSScriptRoot "setup_ollama.ps1") -Model $model
if ($LASTEXITCODE -ne 0) {
    Write-Host "    Continuing without a ready LLM: the app will show evidence summaries until Ollama is ready." -ForegroundColor Yellow
}

if ($LoadDemo) {
    Write-Host "==> Loading synthetic demo data" -ForegroundColor Cyan
    & $venvPy scripts\load_demo_data.py
}

Write-Host "==> Starting Streamlit on http://localhost:$Port  (press Ctrl+C to stop)" -ForegroundColor Cyan
& $venvPy -m streamlit run app.py --server.port $Port --server.address localhost --server.headless false --browser.gatherUsageStats false
