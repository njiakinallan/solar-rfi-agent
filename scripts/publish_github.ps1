<#
.SYNOPSIS
  Publish the project to GitHub with the GitHub CLI - only after explicit confirmation.
.DESCRIPTION
  1. Runs the publish safety check (no secrets, no real RFIs/manuals, synthetic data only).
  2. Verifies 'gh' is installed and logged in to the account named by -Owner.
  3. Shows the exact target (owner/repo, visibility) and asks you to type it to confirm.
  4. Commits and creates the repository, then pushes.
  GitHub repositories (public or private) are free; no billing is needed.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\publish_github.ps1 -Owner your-user -Repo solar-rfi-agent -Visibility private
#>
param(
    [Parameter(Mandatory = $true)][string]$Owner,
    [Parameter(Mandatory = $true)][string]$Repo,
    [Parameter(Mandatory = $true)][ValidateSet("public", "private")][string]$Visibility
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Host "Git is not installed: https://git-scm.com/download/win"; exit 1 }
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "GitHub CLI is not installed. Install it free:  winget install --id GitHub.cli -e" -ForegroundColor Yellow
    Write-Host "Then log in:  gh auth login    (or follow documentation\GITHUB_PUBLISHING.md for the manual method)"
    exit 1
}
$null = & gh auth status 2>&1
if ($LASTEXITCODE -ne 0) { Write-Host "GitHub CLI is not logged in. Run:  gh auth login" -ForegroundColor Yellow; exit 1 }
$login = (& gh api user --jq .login).Trim()
if ($login -ne $Owner) {
    $orgs = @(& gh api user/orgs --jq ".[].login")
    if ($orgs -notcontains $Owner) {
        Write-Host "Logged in as '$login', which cannot create repositories for '$Owner'." -ForegroundColor Yellow
        exit 1
    }
}

if (-not (Test-Path ".git")) { & git init -b main | Out-Null }
Write-Host "==> Running publish safety check" -ForegroundColor Cyan
& $venvPy scripts\check_publish_safety.py
if ($LASTEXITCODE -ne 0) { Write-Host "Fix the problems above before publishing." -ForegroundColor Yellow; exit 1 }

Write-Host ""
Write-Host "About to create https://github.com/$Owner/$Repo  ($Visibility) logged in as '$login'." -ForegroundColor Cyan
$answer = Read-Host "Type '$Owner/$Repo' to confirm"
if ($answer -ne "$Owner/$Repo") { Write-Host "Cancelled - nothing was published."; exit 1 }

& git add -A
$pending = & git status --porcelain
if ($pending) { & git commit -m "Solar RFI Agent: local RAG assistant for solar tracker RFIs" | Out-Null }
& gh repo create "$Owner/$Repo" "--$Visibility" --source . --remote origin --push `
    --description "Local, free and open-source AI assistant for solar tracker construction RFIs (Ollama + ChromaDB + Streamlit)"
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host "Published: https://github.com/$Owner/$Repo" -ForegroundColor Green
