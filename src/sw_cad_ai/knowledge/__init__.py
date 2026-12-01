"""RAG knowledge ingestion and hybrid Gemini/BM25 retrieval over DuckDB."""

from sw_cad_ai.knowledge.store import (
    IngestResult,
    KnowledgeChunkHit,
    KnowledgeStore,
    StorageBudgetStatus,
    embed_text_gemini,
    resolve_gemini_api_key,
)

__all__ = [
    "IngestResult",
    "KnowledgeChunkHit",
    "KnowledgeStore",
    "StorageBudgetStatus",
    "embed_text_gemini",
    "resolve_gemini_api_key",
]
