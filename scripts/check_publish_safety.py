"""Pre-publication safety check: make sure nothing confidential would be pushed to GitHub.

Checks every file Git would publish (tracked + untracked, not ignored):
* no .env / key files and no secret-looking strings (API keys, tokens, private keys),
* no documents outside data/synthetic_examples (real RFIs and manuals must stay local),
* synthetic documents carry the SYNTHETIC banner,
* nothing from database/, logs/, data/interactions/ or backups/, and no file larger than 25 MB.

Usage:  python scripts/check_publish_safety.py      (exit code 0 = safe to publish)
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DOCUMENT_EXT = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".msg", ".eml"}
ALLOWED_DOC_DIR = "data/synthetic_examples/"
FORBIDDEN_DIRS = ("database/", "logs/", "data/interactions/", "data/processed/", "data/historical_rfis/",
                  "data/installation_manuals/", "backups/", ".venv/")
SECRET_PATTERNS = {
    "OpenAI-style key": r"sk-[A-Za-z0-9_\-]{20,}",
    "Anthropic key": r"sk-ant-[A-Za-z0-9_\-]{20,}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "Google API key": r"AIza[0-9A-Za-z_\-]{35}",
    "Hugging Face token": r"hf_[A-Za-z0-9]{30,}",
    "Private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
}


def files_to_publish() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
        return [line.strip() for line in out.splitlines() if line.strip()]
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Not a Git repository yet - run 'git init' first so .gitignore rules can be evaluated.")
        sys.exit(2)


def check() -> list[str]:
    from knowledge_base.document_processor import extract_document

    problems = []
    for rel in files_to_publish():
        path = ROOT / rel
        if not path.is_file():
            continue
        lower = rel.lower()
        if rel.endswith("/.gitkeep"):
            continue
        if Path(rel).name in {".env"} or lower.endswith((".pem", ".key", "secrets.toml")):
            problems.append(f"{rel}: secrets file must not be published")
        if any(lower.startswith(d) for d in FORBIDDEN_DIRS):
            problems.append(f"{rel}: local data folder must not be published")
        if path.stat().st_size > 25 * 1024 * 1024:
            problems.append(f"{rel}: file larger than 25 MB")
        suffix = path.suffix.lower()
        if suffix in DOCUMENT_EXT:
            if not lower.startswith(ALLOWED_DOC_DIR):
                problems.append(f"{rel}: document outside {ALLOWED_DOC_DIR} (possible real RFI/manual)")
            else:
                try:
                    doc = extract_document(path)
                    text = doc.full_text + " ".join(" ".join(map(str, t.to_numpy().ravel())) for t in doc.tables)
                    text += " " + path.name
                    if "synthetic" not in text.lower():
                        problems.append(f"{rel}: synthetic example lacks a SYNTHETIC marker")
                except Exception as exc:  # noqa: BLE001
                    problems.append(f"{rel}: could not be verified ({exc})")
        if suffix in {".py", ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".ps1", ".bat", ".example", ".cfg", ".ini"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for label, pattern in SECRET_PATTERNS.items():
                if re.search(pattern, text) and rel != "scripts/check_publish_safety.py":
                    problems.append(f"{rel}: contains something that looks like a {label}")
    return problems


def main() -> int:
    problems = check()
    if problems:
        print("NOT SAFE TO PUBLISH:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"Publish safety check passed ({len(files_to_publish())} files). Only synthetic data is included.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
