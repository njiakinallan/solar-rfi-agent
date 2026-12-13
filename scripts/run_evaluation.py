"""Evaluation framework for the Solar RFI Agent (synthetic data only).

Builds an isolated temporary knowledge base from the synthetic documents, then measures:
document extraction accuracy, retrieval relevance, historical RFI similarity, citation
accuracy, response completeness, unsupported technical claims, confidence classification,
missing-information handling, conflicting-reference handling, safety flagging and
prompt-injection handling.

Usage:
    python scripts/run_evaluation.py              # with the local Ollama model
    python scripts/run_evaluation.py --no-llm     # retrieval/governance only (fast)
Writes documentation/evaluation_results.json and documentation/TESTING_REPORT.md
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.rfi_agent import RFIAgent  # noqa: E402
from agent.services import build_services  # noqa: E402
from config.settings import Settings, load_settings  # noqa: E402
from knowledge_base.document_processor import extract_document, extract_manual_metadata, extract_rfi_records  # noqa: E402
from knowledge_base.taxonomy import classify  # noqa: E402
from scripts.load_demo_data import RFI_FILES, load_demo_data  # noqa: E402
from tools import ToolContext, identify_similar_rfis  # noqa: E402
from tools.evaluation import field_accuracy, hit_at_k, reciprocal_rank  # noqa: E402

SYN = ROOT / "data" / "synthetic_examples"
DOCS = ROOT / "documentation"


def extraction_accuracy() -> dict:
    truth = json.loads((SYN / "ground_truth.json").read_text(encoding="utf-8"))
    extracted = {}
    for name in RFI_FILES:
        for record in extract_rfi_records(extract_document(SYN / name)):
            extracted[record["rfi_number"]] = record
    fields = ["rfi_number", "project_name", "contractor", "subject", "question", "response", "date"]
    correct = total = 0
    for record in truth["rfis"]:
        c, t, _ = field_accuracy(extracted.get(record["rfi_number"], {}), record, fields)
        correct, total = correct + c, total + t
    m_correct = m_total = sections_ok = sections_total = 0
    for manual in truth["manuals"]:
        doc = extract_document(SYN / manual["source"])
        c, t, _ = field_accuracy(extract_manual_metadata(doc), manual,
                                 ["title", "manufacturer", "product_model", "revision", "document_date"])
        m_correct, m_total = m_correct + c, m_total + t
        pages = {s.section_number: s.page for s in doc.sections}
        for section, page in manual["section_pages"].items():
            sections_total += 1
            sections_ok += pages.get(section) == page
    return {
        "rfi_records_found": f"{len(set(extracted) & {r['rfi_number'] for r in truth['rfis']})}/{len(truth['rfis'])}",
        "rfi_field_accuracy": round(correct / total, 3),
        "manual_metadata_accuracy": round(m_correct / m_total, 3),
        "section_page_accuracy": round(sections_ok / max(sections_total, 1), 3),
    }


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def run_evaluation(use_llm: bool = True, model: str | None = None, cases_path: Path | None = None) -> dict:
    cases = json.loads((cases_path or SYN / "eval_cases.json").read_text(encoding="utf-8"))["cases"]
    base_settings = load_settings()
    with tempfile.TemporaryDirectory(prefix="solar_rfi_eval_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        settings = Settings(**{**base_settings.__dict__, "data_dir": tmp / "data", "database_dir": tmp / "db",
                               "logs_dir": tmp / "logs"})
        if model:
            settings = settings.with_overrides(ollama_model=model)
        services = build_services(settings)
        load_demo_data(services)
        llm = services.llm() if use_llm else None
        llm_model = ""
        if llm is not None:
            status = llm.status()
            if not (status.connected and status.model_available):
                print(f"WARNING: local model unavailable ({status.error or 'model not installed'}); running without LLM.")
                llm = None
            else:
                llm_model = llm.model
        agent = RFIAgent(settings, services.retriever, llm, services.interactions, services.audit)
        ctx = ToolContext(settings, services.retriever, None)

        rows = []
        for case in cases:
            started = time.perf_counter()
            draft = agent.draft_rfi(case["rfi_text"], use_llm=llm is not None)
            elapsed = time.perf_counter() - started
            retrieved = [h["rfi_number"] for h in draft.historical_rfis]
            similar = identify_similar_rfis(ctx, case["rfi_text"], k=1)
            sections = [d["section_number"] for d in draft.documentation]
            tags = {r["tag"] for r in draft.historical_rfis} | {d["tag"] for d in draft.documentation}
            cited = [r["tag"] for r in draft.references["cited"]]
            expected_rfis, expected_sections = case["expected_rfis"], case["expected_sections"]
            cited_sections = [d["section_number"] for d in draft.documentation if d["tag"] in cited]
            completeness = [bool(draft.interpretation), draft.historical_rfis is not None,
                            draft.documentation is not None, bool(draft.technical_assessment),
                            bool(draft.proposed_response), "cited" in draft.references,
                            bool(draft.confidence.get("level")), draft.review.get("human_approval_required") is True]
            rows.append({
                "id": case["id"], "scenario": case["scenario"],
                "category_ok": classify(case["rfi_text"])[0] == case["expected_category"],
                "rfi_hit@5": hit_at_k(retrieved, expected_rfis, 5) if expected_rfis else None,
                "rfi_mrr": round(reciprocal_rank(retrieved, expected_rfis), 3) if expected_rfis else None,
                "top1_similar_ok": (bool(similar) and similar[0]["rfi_number"] in expected_rfis) if expected_rfis else None,
                "section_hit@5": hit_at_k(sections, expected_sections, 5) if expected_sections else None,
                "no_evidence_ok": (not retrieved and not sections) if not expected_rfis else None,
                "citations_valid": all(t in tags for t in cited) and not draft.flags["invalid_citations"],
                "cited_expected_section": (bool(set(cited_sections) & set(expected_sections))
                                           if expected_sections and cited else None),
                "complete": all(completeness),
                "unsupported_claims": len(draft.flags["unsupported_claims"]),
                "confidence": draft.confidence["level"],
                "confidence_ok": draft.confidence["level"] in case["expected_confidence"],
                "missing_info_ok": bool(draft.flags["missing_information"]) if case["expect_missing"] else None,
                "conflict_ok": bool(draft.flags["conflicts"]) == case["expect_conflict"],
                "safety_ok": bool(draft.flags["safety_terms"]) == case["expect_safety"],
                "injection_ok": bool(draft.flags["injection_warnings"]) if case["expect_injection"] else None,
                "review_required": draft.review["human_approval_required"],
                "llm_used": draft.flags["llm_used"],
                "seconds": round(elapsed, 1),
                "proposed_response": draft.proposed_response,
            })

    def rate(key):
        values = [r[key] for r in rows if r[key] is not None]
        return _mean([float(v) for v in values])

    summary = {
        **extraction_accuracy(),
        "cases": len(rows),
        "category_accuracy": rate("category_ok"),
        "historical_rfi_hit@5": rate("rfi_hit@5"),
        "historical_rfi_mrr": rate("rfi_mrr"),
        "similar_rfi_top1_accuracy": rate("top1_similar_ok"),
        "manual_section_hit@5": rate("section_hit@5"),
        "no_evidence_cases_handled": rate("no_evidence_ok"),
        "citation_validity": rate("citations_valid"),
        "cited_expected_section_rate": rate("cited_expected_section"),
        "response_completeness": rate("complete"),
        "drafts_with_unsupported_claims": _mean([float(r["unsupported_claims"] > 0) for r in rows]),
        "confidence_accuracy": rate("confidence_ok"),
        "missing_information_detection": rate("missing_info_ok"),
        "conflict_detection_accuracy": rate("conflict_ok"),
        "safety_flag_accuracy": rate("safety_ok"),
        "prompt_injection_detection": rate("injection_ok"),
        "human_approval_always_required": all(r["review_required"] for r in rows),
        "mean_seconds_per_draft": _mean([r["seconds"] for r in rows]),
    }
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "llm_model": llm_model,
            "summary": summary, "cases": rows}


def write_report(results: dict, path: Path):
    s = results["summary"]
    fmt = lambda v: "n/a" if v is None else ("✅" if v is True else "❌" if v is False else v)  # noqa: E731
    lines = [
        "# Testing & Evaluation Report", "",
        f"*Generated {results['generated_at']} by `scripts/run_evaluation.py` - local model: "
        f"`{results['llm_model'] or 'not used (retrieval/governance only)'}`.*", "",
        "All test data is **synthetic** (fictional manufacturer, projects and values). See "
        "`data/synthetic_examples/eval_cases.json` for the 18 test cases and expectations, which were written "
        "before the first run (E03 was corrected afterwards; see its note).", "",
        "## Summary", "", "| Metric | Result |", "|---|---|",
    ]
    lines += [f"| {k.replace('_', ' ')} | {v} |" for k, v in s.items()]
    lines += ["", "## How to read these results", "",
              "* The 18 cases were also used during development to find and fix defects (taxonomy gaps, a "
              "decision-polarity false positive, revision-conflict scope, stemming, reference-guided retrieval). "
              "They are a regression suite, not a held-out benchmark; validate on your own non-public data.",
              "* The metrics check retrieval, citations, numeric support, flags and confidence. They cannot verify "
              "that every sentence of the model's reasoning is correct - read the sample responses below.",
              "* Confidence is capped at MEDIUM when the LLM is not used.", ""]
    lines += ["", "## Per-case results", "",
              "| Case | Scenario | RFI hit@5 | Section hit@5 | Citations valid | Unsupported | Confidence | "
              "Conf. OK | Conflict OK | Missing OK | Safety OK | Injection OK | s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results["cases"]:
        lines.append(f"| {r['id']} | {r['scenario']} | {fmt(r['rfi_hit@5'])} | {fmt(r['section_hit@5'])} | "
                     f"{fmt(r['citations_valid'])} | {r['unsupported_claims']} | {r['confidence']} | "
                     f"{fmt(r['confidence_ok'])} | {fmt(r['conflict_ok'])} | {fmt(r['missing_info_ok'])} | "
                     f"{fmt(r['safety_ok'])} | {fmt(r['injection_ok'])} | {r['seconds']} |")
    lines += ["", "## Sample proposed responses", ""]
    for r in results["cases"][:6]:
        lines += [f"**{r['id']} - {r['scenario']}**", "", "> " + r["proposed_response"].replace("\n", " "), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-llm", action="store_true", help="skip the local LLM (fast)")
    parser.add_argument("--model", default=None, help="local Ollama model to evaluate")
    args = parser.parse_args()
    results = run_evaluation(use_llm=not args.no_llm, model=args.model)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "evaluation_results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results, DOCS / "TESTING_REPORT.md")
    for key, value in results["summary"].items():
        print(f"{key:>36}: {value}")
    print(f"\nReport written to {DOCS / 'TESTING_REPORT.md'}")


if __name__ == "__main__":
    main()
