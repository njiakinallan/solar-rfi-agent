# Installation (Windows 10/11)

Everything below is free. No account, API key or payment method is needed.

## Requirements

| Item | Minimum | Notes |
|---|---|---|
| Windows | 10 or 11, 64-bit | |
| RAM | 8 GB (16 GB recommended) | `llama3.2` needs ~3 GB while generating |
| Disk | ~6 GB | Python packages incl. CPU PyTorch ~2 GB, model ~2 GB |
| Python | 3.11 - 3.14 | https://www.python.org/downloads/windows/ - tick **Add python.exe to PATH** |
| Ollama | any recent version | https://ollama.com/download/windows |
| GPU | not required | Ollama uses a supported GPU automatically if present |

## 1. Install and verify Ollama

1. Download the installer from https://ollama.com/download/windows (or `winget install --id Ollama.Ollama -e`)
   and run it with the default options. No sign-in is required - sign-in is only for Ollama's cloud
   models, which this project does not use (the app refuses `-cloud` models).
2. Open a **new** PowerShell window:
   ```powershell
   ollama --version
   ollama pull llama3.2          # or: powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
   ollama list                   # llama3.2:latest should be listed
   ```
3. Verify: `powershell -ExecutionPolicy Bypass -File scripts\setup_ollama.ps1` - prints `[OK]` for the
   installation, the server at `http://localhost:11434`, and the model.

## 2. Install the project

```powershell
cd path\to\solar_rfi_agent
powershell -ExecutionPolicy Bypass -File scripts\install.ps1      # or double-click install.bat
```

The installer:
1. finds Python 3.11+ (prefers 3.14 → 3.11 via the `py` launcher),
2. creates `.venv`,
3. runs `scripts\install_dependencies.py` (pip install, import checks, one-time ~90 MB download of the
   embedding model from the public Hugging Face hub - afterwards it works offline),
4. checks Ollama and the model and prints instructions for anything missing.

Manual alternative:
```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```
`requirements-lock.txt` lists the exact versions that were tested.

## 3. Optional configuration

Copy `.env.example` to `.env` and adjust (model, temperature, retrieval sizes, folders). Never commit `.env`.

## 4. Start

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1      # or double-click start_app.bat
powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1 -LoadDemo -Port 8502
```
The script starts `ollama serve` when it is not running, then opens http://localhost:8501.
The server listens on `localhost` only.

**VS Code:** open the folder → *Python: Select Interpreter* → `.venv` → Run and Debug →
*Solar RFI Agent (Streamlit)*.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Ollama not reachable" in the sidebar | run `ollama serve` (or restart via `start_app.bat`) |
| "Model ... is not installed" | `ollama pull llama3.2` or choose another local model in *Agent configuration* |
| Draft takes several minutes | normal on slow CPUs; use a smaller model (`qwen2.5:1.5b`) or switch *Use local LLM* off for evidence summaries |
| `running scripts is disabled on this system` | use `powershell -ExecutionPolicy Bypass -File ...` or the `.bat` launchers |
| pip cannot find a wheel | use Python 3.12-3.14 |
| Scanned PDF gives "No text could be extracted" | run OCR first (the app does not OCR images) |
