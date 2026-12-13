"""Agent tools. Importing this package registers every tool in ``TOOL_REGISTRY``."""
from tools.base import TOOL_REGISTRY, ToolContext
from tools.evaluation import evaluate_response_confidence
from tools.manual_search import retrieve_document_section, search_all_documents, search_installation_manuals
from tools.response_generator import flag_missing_information, generate_rfi_draft
from tools.rfi_search import (
    compare_historical_responses,
    extract_rfi_metadata,
    identify_similar_rfis,
    search_historical_rfis,
)

__all__ = [
    "TOOL_REGISTRY", "ToolContext", "search_historical_rfis", "search_installation_manuals",
    "search_all_documents", "retrieve_document_section", "identify_similar_rfis",
    "compare_historical_responses", "extract_rfi_metadata", "generate_rfi_draft",
    "evaluate_response_confidence", "flag_missing_information",
]
