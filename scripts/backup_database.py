"""Create a timestamped ZIP backup of the local knowledge base, registry, interactions and audit log.

Usage:  python scripts/backup_database.py [--output-dir backups]
Backups stay on this computer (the backups/ folder is excluded from Git).
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import Settings, load_settings  # noqa: E402


def backup(settings: Settings, output_dir: Path | None = None) -> Path:
    output_dir = output_dir or (ROOT / "backups")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"solar_rfi_backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
    folders = {"database": settings.database_dir, "processed": settings.processed_dir,
               "interactions": settings.interactions_dir, "logs": settings.logs_dir}
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for label, folder in folders.items():
            if not folder.exists():
                continue
            for path in folder.rglob("*"):
                if path.is_file():
                    archive.write(path, f"{label}/{path.relative_to(folder)}")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()
    print(f"Backup written to {backup(load_settings(), args.output_dir)}")


if __name__ == "__main__":
    main()
