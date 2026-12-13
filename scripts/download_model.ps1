<#
.SYNOPSIS
  Download an open-weight model into the LOCAL Ollama store (free; runs on this computer).
.DESCRIPTION
  Recommended CPU-friendly models (all free to download):
    llama3.2      ~2.0 GB  (default; Llama 3.2 Community License)
    qwen2.5:3b    ~1.9 GB  (Apache-2.0)
    phi3.5        ~2.2 GB  (MIT)
    llama3.1:8b   ~4.9 GB  (better answers, slower on CPU; 16 GB RAM recommended)
  Ollama "-cloud" models are refused: they run on remote servers.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1 -Model qwen2.5:3b
#>
param([string]$Model = "llama3.2")

if ($Model -match "cloud") {
    Write-Host "Refusing '$Model': Ollama cloud models run remotely. Choose a local model." -ForegroundColor Yellow
    exit 1
}
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host "Ollama is not installed. Run scripts\setup_ollama.ps1 for instructions." -ForegroundColor Yellow
    exit 1
}
Write-Host "Downloading local model '$Model' with Ollama (this can take several minutes) ..." -ForegroundColor Cyan
& ollama pull $Model
if ($LASTEXITCODE -ne 0) { Write-Host "Download failed. Is 'ollama serve' running?" -ForegroundColor Yellow; exit 1 }
Write-Host ""
& ollama list
Write-Host ""
Write-Host "Done. Set OLLAMA_MODEL=$Model in .env (or pick it in the app sidebar)." -ForegroundColor Green
