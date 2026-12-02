"""RAG knowledge ingestion and persistent DuckDB Engineering Brain."""

from sw_cad_ai.knowledge.brain_store import (
    BrainRecordKind,
    CacheWriteResult,
    EngineeringBrainStore,
    EngineeringConsultation,
    default_brain_db_path,
)
from sw_cad_ai.knowledge.store import (
    IngestResult,
    KnowledgeChunkHit,
    KnowledgeStore,
    StorageBudgetStatus,
    embed_text_gemini,
    resolve_gemini_api_key,
)

__all__ = [
    "BrainRecordKind",
    "CacheWriteResult",
    "EngineeringBrainStore",
    "EngineeringConsultation",
    "IngestResult",
    "KnowledgeChunkHit",
    "KnowledgeStore",
    "StorageBudgetStatus",
    "default_brain_db_path",
    "embed_text_gemini",
    "resolve_gemini_api_key",
]
