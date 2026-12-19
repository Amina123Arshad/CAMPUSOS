from __future__ import annotations

from app.ai.knowledge_base import (
    KNOWLEDGE_DIR,
    SOURCE_SPECS,
    chunk_text,
    clean_markdown,
    ingest_knowledge_base,
)
from app.ai.retrieval import LocalRetrievalEngine, RetrievalResult, RetrievedChunk
from app.ai.runtime import (
    INSUFFICIENT_EVIDENCE,
    AiRuntime,
    GeminiProvider,
    GeminiResponseError,
    GeminiUnavailableError,
    application_context,
    build_deterministic_summary,
    build_management_explanation,
    evidence_strength,
    normalize_assistant_question,
)

__all__ = [
    "AiRuntime",
    "GeminiProvider",
    "GeminiResponseError",
    "GeminiUnavailableError",
    "INSUFFICIENT_EVIDENCE",
    "KNOWLEDGE_DIR",
    "LocalRetrievalEngine",
    "RetrievalResult",
    "RetrievedChunk",
    "SOURCE_SPECS",
    "application_context",
    "build_deterministic_summary",
    "build_management_explanation",
    "evidence_strength",
    "normalize_assistant_question",
    "chunk_text",
    "clean_markdown",
    "ingest_knowledge_base",
]
