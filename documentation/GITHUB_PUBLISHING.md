# Publishing to GitHub

GitHub repositories (public or private) are free. Decide three things **before** publishing:
the GitHub account (or organization), the repository name, and the visibility (public/private).

## 0. Safety first

```powershell
.venv\Scripts\python.exe scripts\check_publish_safety.py
```
It must pass. It blocks `.env`/key files, secret-looking strings, local data folders (database, logs,
interactions, uploads), documents outside `data/synthetic_examples/`, and synthetic files without the
SYNTHETIC marker. Never publish real RFIs, confidential manuals, proprietary documentation or API keys.

## Option A - GitHub CLI (scripted)

```powershell
winget install --id GitHub.cli -e      # free
gh auth login                          # GitHub.com → HTTPS → login with a web browser
powershell -ExecutionPolicy Bypass -File scripts\publish_github.ps1 -Owner <account> -Repo solar-rfi-agent -Visibility private
```
The script runs the safety check, verifies the logged-in account, shows the target and asks you to type
`<account>/<repo>` to confirm, then commits and runs `gh repo create ... --source . --push`.

## Option B - manual

1. On https://github.com/new create an **empty** repository (no README/license/gitignore), choose
   public or private.
2. In the project folder:
   ```powershell
   git init -b main
   git add -A
   git status            # check that no data/, database/, logs/ or .env files are listed
   git commit -m "Solar RFI Agent: local RAG assistant for solar tracker RFIs"
   git remote add origin https://github.com/<account>/<repo>.git
   git push -u origin main
   ```
   Git for Windows opens a browser window to sign in the first time.

## After publishing

* Add screenshots of the synthetic demo to `documentation/screenshots/`.
* Add repository topics: `rag`, `ollama`, `streamlit`, `chromadb`, `solar`, `engineering`.
* Keep real company data in your local `data/` folders only - they are git-ignored.
