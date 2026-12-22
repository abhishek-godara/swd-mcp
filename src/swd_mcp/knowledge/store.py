"""DuckDB-backed RAG knowledge store with Gemini AI Studio embeddings & offline BM25."""

from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Literal
import urllib.error
import urllib.request

import duckdb
import numpy as np
from pydantic import BaseModel, Field

_DEFAULT_EMBEDDING_MODEL = "models/gemini-embedding-001"
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf"}


def default_project_root() -> Path:
    """Resolve repository root (or current working directory if running outside repo)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


def resolve_gemini_api_key(env_path: str | Path | None = None) -> str | None:
    """Resolve GEMINI_API_KEY from environment or a local .env file."""
    direct = os.environ.get("GEMINI_API_KEY", "").strip()
    if direct:
        return direct

    candidates: list[Path] = []
    if env_path is not None:
        candidates.append(Path(env_path))
    candidates.append(Path.cwd() / ".env")
    candidates.append(default_project_root() / ".env")

    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        try:
            for raw_line in resolved.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key.strip() == "GEMINI_API_KEY":
                    cleaned = val.strip().strip('"').strip("'")
                    if cleaned:
                        return cleaned
        except OSError:
            continue
    return None


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _chunk_markdown_or_text(
    text: str,
    source_label: str,
    max_chars: int = 950,
    overlap_chars: int = 140,
) -> list[tuple[str, str]]:
    """Split text into (section_title, chunk_content) tuples preserving headings."""
    lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_title = Path(source_label).stem
    current_buf: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            if current_buf:
                body = "\n".join(current_buf).strip()
                if body:
                    sections.append((current_title, [body]))
                current_buf = []
            heading = stripped.lstrip("#").strip()
            if heading:
                current_title = heading
        else:
            current_buf.append(line)

    if current_buf:
        body = "\n".join(current_buf).strip()
        if body:
            sections.append((current_title, [body]))

    if not sections and text.strip():
        sections.append((current_title, [text.strip()]))

    chunks: list[tuple[str, str]] = []
    for title, parts in sections:
        full_body = "\n\n".join(parts).strip()
        if len(full_body) <= max_chars:
            chunks.append((title, f"## {title}\n{full_body}"))
            continue

        start = 0
        while start < len(full_body):
            end = min(len(full_body), start + max_chars)
            if end < len(full_body):
                split_nl = full_body.rfind("\n", start + max_chars // 2, end)
                if split_nl > start:
                    end = split_nl
            piece = full_body[start:end].strip()
            if piece:
                chunks.append((title, f"## {title}\n{piece}"))
            if end >= len(full_body):
                break
            start = max(end - overlap_chars, start + 1)

    return chunks


def _read_document_text(path: Path) -> tuple[str | None, str | None]:
    """Read .md, .txt, or .pdf (if pypdf is available). Returns (text, warning)."""
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace"), None
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]
        except ImportError:
            return None, f"Skipped PDF '{path.name}': optional dependency 'pypdf' is not installed."
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        joined = "\n\n".join(p for p in pages if p)
        if not joined:
            return None, f"Skipped PDF '{path.name}': no extractable text found."
        return joined, None
    return None, f"Unsupported extension '{suffix}' for '{path.name}'."


def embed_text_gemini(
    text: str,
    api_key: str,
    model: str = _DEFAULT_EMBEDDING_MODEL,
    timeout_sec: float = 15.0,
) -> list[float]:
    """Request a text embedding from Gemini AI Studio via stdlib urllib."""
    model_path = model if model.startswith("models/") else f"models/{model}"
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_path}:embedContent?key={api_key}"
    payload = json.dumps(
        {
            "model": model_path,
            "content": {"parts": [{"text": text}]},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    values = data.get("embedding", {}).get("values")
    if not isinstance(values, list) or not values:
        raise RuntimeError(f"Unexpected Gemini embedding response: {data}")
    return [float(x) for x in values]


class StorageBudgetStatus(BaseModel):
    """Disk-budget and deduplication metrics for the DuckDB RAG knowledge store."""

    db_path: str
    corpus_bytes: int
    corpus_mb: float
    db_bytes: int
    total_storage_bytes: int
    total_storage_gb: float
    max_storage_gb: float
    budget_utilization_pct: float
    tracked_files: int
    total_chunks: int


class IngestResult(BaseModel):
    """Summary returned after ingesting a knowledge folder into DuckDB."""

    knowledge_dir: str
    db_path: str
    files_scanned: int
    files_ingested: int
    files_skipped_unchanged: int = 0
    files_deduplicated: int = 0
    chunks_total: int
    chunks_updated: int
    embeddings_computed: int
    embedding_model: str | None = None
    corpus_bytes: int = 0
    total_storage_gb: float = 0.0
    max_storage_gb: float = 25.0
    budget_utilization_pct: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class KnowledgeChunkHit(BaseModel):
    """Single retrieved RAG chunk with hybrid/BM25 relevance scores."""

    chunk_id: str
    source_path: str
    section_title: str
    content: str
    score: float
    bm25_score: float
    semantic_score: float | None = None
    search_mode: Literal["hybrid", "bm25_offline"]


class KnowledgeStore:
    """Persistent or in-memory DuckDB RAG store supporting Gemini embeddings & BM25."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        api_key: str | None = None,
        embedding_model: str = _DEFAULT_EMBEDDING_MODEL,
        max_storage_gb: float = 25.0,
    ) -> None:
        if db_path is None:
            resolved_db = str((default_project_root() / "knowledge.duckdb").resolve())
        elif str(db_path) == ":memory:":
            resolved_db = ":memory:"
        else:
            p = Path(db_path).resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            resolved_db = str(p)

        self.db_path = resolved_db
        self.api_key = api_key if api_key is not None else resolve_gemini_api_key()
        self.embedding_model = embedding_model
        self.max_storage_gb = float(max_storage_gb)
        self._conn = duckdb.connect(self.db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                chunk_id VARCHAR PRIMARY KEY,
                source_path VARCHAR NOT NULL,
                section_title VARCHAR NOT NULL,
                chunk_index INTEGER NOT NULL,
                content VARCHAR NOT NULL,
                content_hash VARCHAR NOT NULL,
                token_count INTEGER NOT NULL,
                embedding DOUBLE[]
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_files (
                source_path VARCHAR PRIMARY KEY,
                file_hash VARCHAR NOT NULL,
                file_size_bytes BIGINT NOT NULL,
                chunk_count INTEGER NOT NULL,
                has_embeddings BOOLEAN NOT NULL DEFAULT FALSE
            )
            """
        )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "KnowledgeStore":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def chunk_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone()
        return int(row[0]) if row else 0

    def storage_status(self, max_storage_gb: float | None = None) -> StorageBudgetStatus:
        """Report indexed corpus bytes, DuckDB file size, and utilization vs budget."""
        budget_gb = float(max_storage_gb if max_storage_gb is not None else self.max_storage_gb)
        row = self._conn.execute(
            "SELECT COALESCE(SUM(file_size_bytes), 0), COUNT(*) FROM knowledge_files"
        ).fetchone()
        corpus_bytes = int(row[0]) if row else 0
        tracked_files = int(row[1]) if row else 0

        db_bytes = 0
        if self.db_path != ":memory:":
            db_file = Path(self.db_path)
            if db_file.is_file():
                db_bytes = int(db_file.stat().st_size)

        total_bytes = corpus_bytes + db_bytes
        total_gb = total_bytes / (1024.0**3)
        pct = (total_gb / budget_gb * 100.0) if budget_gb > 0 else 100.0
        return StorageBudgetStatus(
            db_path=self.db_path,
            corpus_bytes=corpus_bytes,
            corpus_mb=round(corpus_bytes / (1024.0**2), 4),
            db_bytes=db_bytes,
            total_storage_bytes=total_bytes,
            total_storage_gb=round(total_gb, 6),
            max_storage_gb=budget_gb,
            budget_utilization_pct=round(pct, 4),
            tracked_files=tracked_files,
            total_chunks=self.chunk_count(),
        )

    def ingest_folder(
        self,
        knowledge_dir: str | Path | None = None,
        *,
        use_embeddings: bool = True,
        force_reindex: bool = False,
        max_storage_gb: float | None = None,
    ) -> IngestResult:
        """Scan knowledge_dir for .md/.txt/.pdf documents and index into DuckDB.

        Performs SHA-256 incremental file deduplication (skipping unchanged files and
        duplicate copies with identical SHA-256 hashes) and tracks disk-budget limits.
        """
        kdir = Path(knowledge_dir) if knowledge_dir is not None else (default_project_root() / "knowledge")
        kdir = kdir.resolve()
        if not kdir.exists():
            raise FileNotFoundError(f"Knowledge directory not found: {kdir}")

        budget_gb = float(max_storage_gb if max_storage_gb is not None else self.max_storage_gb)
        budget_bytes = int(budget_gb * (1024.0**3))

        files = sorted(
            p for p in kdir.rglob("*") if p.is_file() and p.suffix.lower() in _SUPPORTED_EXTENSIONS
        )

        existing_files: dict[str, tuple[str, int, int, bool]] = {
            r[0]: (r[1], int(r[2]), int(r[3]), bool(r[4]))
            for r in self._conn.execute(
                "SELECT source_path, file_hash, file_size_bytes, chunk_count, has_embeddings FROM knowledge_files"
            ).fetchall()
        }
        existing_hashes = {
            r[0]: (r[1], r[2])
            for r in self._conn.execute(
                "SELECT chunk_id, content_hash, embedding IS NOT NULL FROM knowledge_chunks"
            ).fetchall()
        }
        existing_chunk_paths: dict[str, list[str]] = {}
        for cid, spath in self._conn.execute(
            "SELECT chunk_id, source_path FROM knowledge_chunks"
        ).fetchall():
            existing_chunk_paths.setdefault(spath, []).append(cid)

        warnings: list[str] = []
        files_ingested = 0
        files_skipped_unchanged = 0
        files_deduplicated = 0
        chunks_updated = 0
        embeddings_computed = 0
        active_chunk_ids: set[str] = set()
        active_source_paths: set[str] = set()
        seen_file_hashes: dict[str, str] = {}
        should_embed = bool(use_embeddings and self.api_key)
        running_corpus_bytes = 0

        for file_path in files:
            rel_path = file_path.relative_to(kdir).as_posix()
            raw_bytes = file_path.read_bytes()
            file_hash = hashlib.sha256(raw_bytes).hexdigest()
            file_size = len(raw_bytes)

            # Deduplicate identical files located at multiple paths in knowledge_dir
            if file_hash in seen_file_hashes:
                files_deduplicated += 1
                warnings.append(
                    f"Deduplicated '{rel_path}': identical SHA-256 content already indexed from '{seen_file_hashes[file_hash]}'."
                )
                continue

            # Disk-budget guardrail (measured against projected corpus + existing DB bytes)
            db_size = (
                Path(self.db_path).stat().st_size
                if self.db_path != ":memory:" and Path(self.db_path).is_file()
                else 0
            )
            if budget_bytes > 0 and (running_corpus_bytes + db_size + file_size) > budget_bytes:
                warnings.append(
                    f"Storage budget exceeded ({budget_gb:.4f} GB limit): skipped '{rel_path}' ({file_size} bytes)."
                )
                continue

            prev_file = existing_files.get(rel_path)
            if (
                not force_reindex
                and prev_file is not None
                and prev_file[0] == file_hash
                and (prev_file[3] or not should_embed)
            ):
                files_skipped_unchanged += 1
                files_ingested += 1
                seen_file_hashes[file_hash] = rel_path
                active_source_paths.add(rel_path)
                running_corpus_bytes += file_size
                for cid in existing_chunk_paths.get(rel_path, ()):
                    active_chunk_ids.add(cid)
                continue

            text, warn = _read_document_text(file_path)
            if warn:
                warnings.append(warn)
            if not text:
                continue

            seen_file_hashes[file_hash] = rel_path
            active_source_paths.add(rel_path)
            files_ingested += 1
            running_corpus_bytes += file_size

            chunks = _chunk_markdown_or_text(text, source_label=rel_path)
            file_has_emb = True
            for idx, (section_title, content) in enumerate(chunks):
                chunk_id = hashlib.sha256(f"{rel_path}::{idx}".encode("utf-8")).hexdigest()[:24]
                content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
                active_chunk_ids.add(chunk_id)

                prev = existing_hashes.get(chunk_id)
                unchanged = (
                    not force_reindex
                    and prev is not None
                    and prev[0] == content_hash
                    and (prev[1] or not should_embed)
                )
                if unchanged:
                    if not prev[1]:
                        file_has_emb = False
                    continue

                embedding_vec: list[float] | None = None
                if should_embed and self.api_key:
                    try:
                        embedding_vec = embed_text_gemini(
                            content,
                            api_key=self.api_key,
                            model=self.embedding_model,
                        )
                        embeddings_computed += 1
                    except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
                        warnings.append(
                            f"Gemini embedding fallback to BM25 for '{rel_path}#{idx}': {exc}"
                        )
                        should_embed = False
                        file_has_emb = False
                else:
                    file_has_emb = False

                tokens = _tokenize(f"{rel_path} {section_title} {content}")
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO knowledge_chunks (
                        chunk_id, source_path, section_title, chunk_index,
                        content, content_hash, token_count, embedding
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        chunk_id,
                        rel_path,
                        section_title,
                        idx,
                        content,
                        content_hash,
                        len(tokens),
                        embedding_vec,
                    ],
                )
                chunks_updated += 1

            self._conn.execute(
                """
                INSERT OR REPLACE INTO knowledge_files (
                    source_path, file_hash, file_size_bytes, chunk_count, has_embeddings
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [rel_path, file_hash, file_size, len(chunks), file_has_emb],
            )

        # Remove stale chunks and file entries for deleted/deduplicated paths
        stale_ids = [cid for cid in existing_hashes if cid not in active_chunk_ids]
        if stale_ids:
            placeholders = ", ".join("?" for _ in stale_ids)
            self._conn.execute(
                f"DELETE FROM knowledge_chunks WHERE chunk_id IN ({placeholders})",
                stale_ids,
            )
        stale_files = [sp for sp in existing_files if sp not in active_source_paths]
        if stale_files:
            placeholders = ", ".join("?" for _ in stale_files)
            self._conn.execute(
                f"DELETE FROM knowledge_files WHERE source_path IN ({placeholders})",
                stale_files,
            )

        budget_status = self.storage_status(max_storage_gb=budget_gb)
        return IngestResult(
            knowledge_dir=str(kdir),
            db_path=self.db_path,
            files_scanned=len(files),
            files_ingested=files_ingested,
            files_skipped_unchanged=files_skipped_unchanged,
            files_deduplicated=files_deduplicated,
            chunks_total=self.chunk_count(),
            chunks_updated=chunks_updated,
            embeddings_computed=embeddings_computed,
            embedding_model=self.embedding_model if embeddings_computed > 0 else None,
            corpus_bytes=budget_status.corpus_bytes,
            total_storage_gb=budget_status.total_storage_gb,
            max_storage_gb=budget_status.max_storage_gb,
            budget_utilization_pct=budget_status.budget_utilization_pct,
            warnings=warnings,
        )

    def ensure_starter_ingested(
        self,
        knowledge_dir: str | Path | None = None,
        *,
        use_embeddings: bool = True,
    ) -> IngestResult | None:
        """Auto-ingest starter knowledge on first use when store is empty."""
        if self.chunk_count() > 0:
            return None
        kdir = Path(knowledge_dir) if knowledge_dir is not None else (default_project_root() / "knowledge")
        if kdir.exists():
            return self.ingest_folder(kdir, use_embeddings=use_embeddings)
        return None

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        use_embeddings: bool = True,
    ) -> list[KnowledgeChunkHit]:
        """Hybrid (Gemini cosine + BM25) or offline BM25 search over indexed chunks."""
        rows = self._conn.execute(
            """
            SELECT chunk_id, source_path, section_title, content, embedding
            FROM knowledge_chunks
            ORDER BY source_path, chunk_index
            """
        ).fetchall()
        if not rows:
            return []

        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        doc_tokens_list: list[list[str]] = []
        doc_freqs: Counter[str] = Counter()
        for _cid, src, title, content, _emb in rows:
            toks = _tokenize(f"{src} {title} {title} {content}")
            doc_tokens_list.append(toks)
            for t in set(toks):
                doc_freqs[t] += 1

        n_docs = len(rows)
        avgdl = sum(len(t) for t in doc_tokens_list) / max(1, n_docs)
        k1 = 1.5
        b = 0.75

        bm25_raw: list[float] = []
        q_unique = set(query_tokens)
        for toks in doc_tokens_list:
            dl = max(1, len(toks))
            tf_counts = Counter(toks)
            score = 0.0
            for term in q_unique:
                df = doc_freqs.get(term, 0)
                if df == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                tf = tf_counts.get(term, 0)
                if tf > 0:
                    score += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / avgdl))
            bm25_raw.append(score)

        max_bm25 = max(bm25_raw) if bm25_raw else 0.0

        # Optional semantic similarity via Gemini embeddings
        query_emb: np.ndarray | None = None
        has_stored_embs = any(r[4] is not None for r in rows)
        if use_embeddings and self.api_key and has_stored_embs:
            try:
                q_vec = embed_text_gemini(query, api_key=self.api_key, model=self.embedding_model)
                query_emb = np.asarray(q_vec, dtype=float)
            except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError):
                query_emb = None

        semantic_scores: list[float | None] = [None] * n_docs
        if query_emb is not None:
            q_norm = float(np.linalg.norm(query_emb))
            if q_norm > 1e-12:
                for i, (_cid, _src, _title, _content, emb) in enumerate(rows):
                    if emb is None or len(emb) != len(query_emb):
                        continue
                    e_arr = np.asarray(emb, dtype=float)
                    e_norm = float(np.linalg.norm(e_arr))
                    if e_norm > 1e-12:
                        cos_val = float(np.dot(query_emb, e_arr) / (q_norm * e_norm))
                        semantic_scores[i] = max(0.0, cos_val)

        use_hybrid = query_emb is not None and any(s is not None for s in semantic_scores)
        search_mode: Literal["hybrid", "bm25_offline"] = "hybrid" if use_hybrid else "bm25_offline"

        hits: list[KnowledgeChunkHit] = []
        for i, (cid, src, title, content, _emb) in enumerate(rows):
            bm25_norm = (bm25_raw[i] / max_bm25) if max_bm25 > 1e-12 else 0.0
            sem = semantic_scores[i]
            if use_hybrid and sem is not None:
                combined = 0.65 * sem + 0.35 * bm25_norm
            else:
                combined = bm25_raw[i]

            if combined <= 0.0 and not use_hybrid:
                continue

            hits.append(
                KnowledgeChunkHit(
                    chunk_id=cid,
                    source_path=src,
                    section_title=title,
                    content=content,
                    score=round(float(combined), 6),
                    bm25_score=round(float(bm25_raw[i]), 6),
                    semantic_score=round(float(sem), 6) if sem is not None else None,
                    search_mode=search_mode,
                )
            )

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[: max(1, top_k)]
