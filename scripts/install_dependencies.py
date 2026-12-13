"""Install and verify the Python dependencies of the Solar RFI Agent.

Every package is free and open source; nothing requires an account, API key or payment.
Run inside the project's virtual environment:

    .venv\\Scripts\\python.exe scripts\\install_dependencies.py [--skip-embedding-model]
"""
from __future__ import annotations

import argparse
import importlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_IMPORTS = {
    "streamlit": "Streamlit (UI)", "chromadb": "ChromaDB (vector store)",
    "sentence_transformers": "Sentence Transformers (local embeddings)", "pymupdf": "PyMuPDF (PDF)",
    "docx": "python-docx (Word)", "pandas": "pandas", "openpyxl": "openpyxl (Excel)",
    "requests": "requests (local Ollama API)", "dotenv": "python-dotenv", "pytest": "pytest",
}


def run(cmd: list[str]) -> int:
    print("   $", " ".join(cmd))
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-embedding-model", action="store_true",
                        help="do not pre-download the local embedding model")
    args = parser.parse_args()

    if sys.version_info < (3, 11):
        print(f"Python 3.11+ is required (found {sys.version.split()[0]}).")
        return 1
    if sys.prefix == sys.base_prefix:
        print("WARNING: not running inside a virtual environment; packages will be installed globally.")

    print("Upgrading pip ...")
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip", "--quiet"])
    print("Installing requirements.txt ...")
    if run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")]) != 0:
        print("pip install failed. If a package has no wheel for this Python version, install Python 3.12-3.14.")
        return 1

    failed = []
    for module, label in REQUIRED_IMPORTS.items():
        try:
            importlib.import_module(module)
            print(f"   [OK] {label}")
        except Exception as exc:  # noqa: BLE001 - report every import problem
            failed.append(f"{label}: {exc}")
    if failed:
        print("Some packages failed to import:\n  " + "\n  ".join(failed))
        return 1

    if not args.skip_embedding_model:
        sys.path.insert(0, str(ROOT))
        from config.settings import load_settings
        from knowledge_base.embeddings import LocalEmbedder

        model = load_settings().embedding_model
        print(f"Downloading/caching the local embedding model '{model}' (one time, ~90 MB, free) ...")
        dim = LocalEmbedder(model).dimension
        print(f"   [OK] embedding model ready ({dim} dimensions); later runs work offline")
    print("All Python dependencies are installed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
