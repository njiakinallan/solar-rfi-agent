"""Index the SYNTHETIC demonstration documents into the local knowledge base.

Usage:  python scripts/load_demo_data.py [--reset]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS  # noqa: E402

MANUAL_FILES = [
    "ST-1_Installation_Manual_RevB.pdf",
    "ST-1_Installation_Manual_RevC.pdf",
    "ST-1_Foundation_Installation_Guide_RevA.docx",
    "ST-1_Fastener_Torque_Specification_RevD.txt",
]
RFI_FILES = [
    "synthetic_rfi_log_2022_2025.xlsx",
    "synthetic_rfi_log_bluewater.csv",
    "synthetic_rfi_package_cedar_flats.docx",
    "synthetic_rfi_form_SR-4001.pdf",
]


def load_demo_data(services, reset: bool = False) -> list:
    """Index the synthetic documents. Returns a list of IngestionResult."""
    if reset:
        services.store.reset()
        services.ingestion.registry.save({})
    folder = services.settings.synthetic_dir
    missing = [f for f in MANUAL_FILES + RFI_FILES if not (folder / f).exists()]
    if missing:
        from scripts.generate_synthetic_data import main as generate
        generate()
    results = []
    for name in MANUAL_FILES:
        results.append(services.ingestion.ingest_file(folder / name, COLLECTION_MANUALS))
    for name in RFI_FILES:
        results.append(services.ingestion.ingest_file(folder / name, COLLECTION_RFIS))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="clear the knowledge base first")
    args = parser.parse_args()
    from agent.services import build_services

    services = build_services()
    for r in load_demo_data(services, reset=args.reset):
        print(f"[{r.status:>9}] {r.filename}: {r.message}")
    print(f"Historical RFIs indexed: {services.store.count(COLLECTION_RFIS)}; "
          f"manual chunks indexed: {services.store.count(COLLECTION_MANUALS)}")


if __name__ == "__main__":
    main()
