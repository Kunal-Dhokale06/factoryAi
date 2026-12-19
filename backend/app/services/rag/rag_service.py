"""Factory Knowledge RAG service using PostgreSQL + pgvector and NVIDIA Embeddings."""

from __future__ import annotations

import hashlib
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import DomainValidationError
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.nvidia.embedding_service import NvidiaEmbeddingService

logger = logging.getLogger(__name__)

DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parents[4] / "knowledge_base" / "documents"


@dataclass(frozen=True)
class RagSearchMatch:
    """Retrieved knowledge chunk with similarity score and source attribution."""

    chunk_id: str
    document_id: str
    doc_code: str
    title: str
    category: str
    machine_type: Optional[str]
    source_uri: str
    chunk_index: int
    similarity_score: float
    content: str
    embedding_provider: str


def chunk_text(
    content: str,
    chunk_size: int = 500,
    chunk_overlap: int = 80,
) -> List[str]:
    """Split text into overlapping chunks along paragraph/word boundaries."""
    cleaned = " ".join(content.split())
    if not cleaned:
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap >= chunk_size:
        chunk_overlap = max(0, chunk_size // 5)

    words = cleaned.split(" ")
    chunks: List[str] = []
    start = 0
    while start < len(words):
        current_words: List[str] = []
        current_len = 0
        idx = start
        while idx < len(words):
            word = words[idx]
            add_len = len(word) + (1 if current_words else 0)
            if current_words and current_len + add_len > chunk_size:
                break
            current_words.append(word)
            current_len += add_len
            idx += 1

        chunks.append(" ".join(current_words))
        if idx >= len(words):
            break

        # Step back by overlap characters
        overlap_chars = 0
        back_steps = 0
        for w in reversed(current_words):
            overlap_chars += len(w) + 1
            back_steps += 1
            if overlap_chars >= chunk_overlap:
                break
        start = max(start + 1, idx - back_steps)

    return chunks


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return round(dot / (na * nb), 6)


class FactoryKnowledgeRagService:
    """Ingests, chunks, embeds, stores, and retrieves factory knowledge documents."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        embedding_service: Optional[NvidiaEmbeddingService] = None,
        knowledge_dir: Optional[Path] = None,
    ) -> None:
        self._session_factory = session_factory
        self._embedding_service = embedding_service or NvidiaEmbeddingService()
        self._knowledge_dir = knowledge_dir or DEFAULT_KNOWLEDGE_DIR

    @property
    def embedding_service(self) -> NvidiaEmbeddingService:
        return self._embedding_service

    def list_source_files(self) -> List[Path]:
        """List real user-supplied knowledge documents on disk (excludes .gitkeep)."""
        if not self._knowledge_dir.exists():
            return []
        return sorted(
            p
            for p in self._knowledge_dir.rglob("*")
            if p.is_file() and p.name != ".gitkeep" and p.suffix.lower() in (".md", ".txt", ".rst")
        )

    async def get_status(self) -> Dict[str, Any]:
        """Report honest pgvector readiness, indexed counts, and disk document presence."""
        disk_files = self.list_source_files()
        pgvector_enabled = False
        doc_count = 0
        chunk_count = 0
        providers: List[str] = []

        async with self._session_factory() as session:
            bind = session.get_bind()
            dialect = bind.dialect.name if bind is not None else "unknown"
            if dialect == "postgresql":
                ext_row = (
                    await session.execute(
                        text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
                    )
                ).scalar_one_or_none()
                pgvector_enabled = ext_row == "vector"

            doc_count = (await session.execute(select(func.count(KnowledgeDocument.id)))).scalar_one()
            chunk_count = (await session.execute(select(func.count(KnowledgeChunk.id)))).scalar_one()
            providers = list(
                (
                    await session.execute(
                        select(KnowledgeDocument.embedding_provider).distinct()
                    )
                ).scalars().all()
            )

        return {
            "pgvector_supported": pgvector_enabled,
            "documents_indexed": doc_count,
            "chunks_indexed": chunk_count,
            "embedding_providers_used": providers,
            "source_files_on_disk": [str(p.name) for p in disk_files],
            "knowledge_dir": str(self._knowledge_dir),
            "note": (
                "No real documents indexed yet; supply documents via POST /api/nvidia/rag/ingest "
                "or place .md/.txt files in knowledge_base/documents/."
                if doc_count == 0
                else "Knowledge base indexed and searchable."
            ),
        }

    async def ingest_document(
        self,
        doc_code: str,
        title: str,
        category: str,
        content: str,
        source_uri: str,
        machine_type: Optional[str] = None,
        chunk_size: int = 500,
        chunk_overlap: int = 80,
        allow_local_fallback: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Chunk, embed, and persist a single knowledge document idempotently."""
        chunks = chunk_text(content, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        if not chunks:
            raise DomainValidationError(
                "EMPTY_DOCUMENT_CONTENT",
                "Document content produced zero text chunks.",
            )

        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        emb_batch = await self._embedding_service.embed_texts(
            chunks,
            input_type="passage",
            allow_local_fallback=allow_local_fallback,
        )

        now = datetime.now(timezone.utc)
        async with self._session_factory() as session:
            async with session.begin():
                existing = (
                    await session.execute(
                        select(KnowledgeDocument).where(KnowledgeDocument.doc_code == doc_code)
                    )
                ).scalar_one_or_none()

                if existing is not None:
                    if (
                        existing.content_hash == content_hash
                        and existing.embedding_model == emb_batch.model
                        and existing.embedding_provider == emb_batch.provider
                    ):
                        return {
                            "document_id": str(existing.id),
                            "doc_code": existing.doc_code,
                            "status": "unchanged",
                            "chunk_count": existing.chunk_count,
                            "embedding_provider": existing.embedding_provider,
                            "embedding_model": existing.embedding_model,
                            "embedding_dim": existing.embedding_dim,
                        }
                    await session.execute(
                        delete(KnowledgeChunk).where(KnowledgeChunk.document_id == existing.id)
                    )
                    doc = existing
                    doc.title = title
                    doc.category = category
                    doc.machine_type = machine_type
                    doc.source_uri = source_uri
                    doc.content_hash = content_hash
                    doc.embedding_model = emb_batch.model
                    doc.embedding_provider = emb_batch.provider
                    doc.embedding_dim = emb_batch.dimension
                    doc.chunk_count = len(chunks)
                else:
                    doc = KnowledgeDocument(
                        id=uuid4(),
                        doc_code=doc_code,
                        title=title,
                        category=category,
                        machine_type=machine_type,
                        source_uri=source_uri,
                        content_hash=content_hash,
                        embedding_model=emb_batch.model,
                        embedding_provider=emb_batch.provider,
                        embedding_dim=emb_batch.dimension,
                        chunk_count=len(chunks),
                        created_at=now,
                    )
                    session.add(doc)
                    await session.flush()

                for idx, (chunk_str, vec) in enumerate(zip(chunks, emb_batch.vectors)):
                    session.add(
                        KnowledgeChunk(
                            id=uuid4(),
                            document_id=doc.id,
                            chunk_index=idx,
                            content=chunk_str,
                            chunk_metadata={"doc_code": doc_code, "title": title, "category": category},
                            embedding=vec,
                            embedding_dim=emb_batch.dimension,
                            created_at=now,
                        )
                    )

        return {
            "document_id": str(doc.id),
            "doc_code": doc.doc_code,
            "status": "indexed",
            "chunk_count": len(chunks),
            "embedding_provider": emb_batch.provider,
            "embedding_model": emb_batch.model,
            "embedding_dim": emb_batch.dimension,
        }

    async def ingest_directory(
        self, allow_local_fallback: Optional[bool] = None
    ) -> Dict[str, Any]:
        """Scan knowledge_base/documents/ and ingest any real files present."""
        files = self.list_source_files()
        if not files:
            return {
                "ingested_count": 0,
                "documents": [],
                "message": "No real documents found in knowledge_base/documents/.",
            }

        results = []
        for fpath in files:
            text_data = fpath.read_text(encoding="utf-8")
            res = await self.ingest_document(
                doc_code=fpath.stem,
                title=fpath.stem.replace("_", " ").replace("-", " ").title(),
                category="manual",
                content=text_data,
                source_uri=str(fpath),
                allow_local_fallback=allow_local_fallback,
            )
            results.append(res)
        return {
            "ingested_count": len(results),
            "documents": results,
            "message": f"Processed {len(results)} document(s) from {self._knowledge_dir}.",
        }

    async def search(
        self,
        query: str,
        top_k: int = 5,
        category: Optional[str] = None,
        machine_type: Optional[str] = None,
        allow_local_fallback: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Embed query and retrieve top-k relevant chunks with source references."""
        emb_batch = await self._embedding_service.embed_texts(
            [query],
            input_type="query",
            allow_local_fallback=allow_local_fallback,
        )
        query_vec = emb_batch.vectors[0]

        matches: List[RagSearchMatch] = []
        async with self._session_factory() as session:
            bind = session.get_bind()
            dialect = bind.dialect.name if bind is not None else "sqlite"

            if dialect == "postgresql":
                distance_expr = KnowledgeChunk.embedding.cosine_distance(query_vec)
                stmt = (
                    select(KnowledgeChunk, KnowledgeDocument, distance_expr.label("distance"))
                    .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                    .where(
                        KnowledgeChunk.embedding_dim == emb_batch.dimension,
                        KnowledgeDocument.embedding_provider == emb_batch.provider,
                    )
                )
                if category is not None:
                    stmt = stmt.where(KnowledgeDocument.category == category)
                if machine_type is not None:
                    stmt = stmt.where(KnowledgeDocument.machine_type == machine_type)
                stmt = stmt.order_by(distance_expr).limit(top_k)
                rows = (await session.execute(stmt)).all()
                for chunk, doc, dist in rows:
                    sim = round(max(0.0, min(1.0, 1.0 - float(dist or 0.0))), 6)
                    matches.append(
                        RagSearchMatch(
                            chunk_id=str(chunk.id),
                            document_id=str(doc.id),
                            doc_code=doc.doc_code,
                            title=doc.title,
                            category=doc.category,
                            machine_type=doc.machine_type,
                            source_uri=doc.source_uri,
                            chunk_index=chunk.chunk_index,
                            similarity_score=sim,
                            content=chunk.content,
                            embedding_provider=doc.embedding_provider,
                        )
                    )
            else:
                stmt = (
                    select(KnowledgeChunk, KnowledgeDocument)
                    .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                    .where(
                        KnowledgeChunk.embedding_dim == emb_batch.dimension,
                        KnowledgeDocument.embedding_provider == emb_batch.provider,
                    )
                )
                if category is not None:
                    stmt = stmt.where(KnowledgeDocument.category == category)
                if machine_type is not None:
                    stmt = stmt.where(KnowledgeDocument.machine_type == machine_type)
                rows = (await session.execute(stmt)).all()
                scored = []
                for chunk, doc in rows:
                    vec = list(chunk.embedding)
                    sim = _cosine_similarity(query_vec, vec)
                    scored.append((sim, chunk, doc))
                scored.sort(key=lambda item: item[0], reverse=True)
                for sim, chunk, doc in scored[:top_k]:
                    matches.append(
                        RagSearchMatch(
                            chunk_id=str(chunk.id),
                            document_id=str(doc.id),
                            doc_code=doc.doc_code,
                            title=doc.title,
                            category=doc.category,
                            machine_type=doc.machine_type,
                            source_uri=doc.source_uri,
                            chunk_index=chunk.chunk_index,
                            similarity_score=sim,
                            content=chunk.content,
                            embedding_provider=doc.embedding_provider,
                        )
                    )

        assembled_context = "\n\n".join(
            f"[{m.doc_code} | {m.title} | chunk {m.chunk_index} | score={m.similarity_score:.3f}]\n{m.content}"
            for m in matches
        )
        return {
            "query": query,
            "query_embedding_provider": emb_batch.provider,
            "query_embedding_model": emb_batch.model,
            "match_count": len(matches),
            "matches": [m.__dict__ for m in matches],
            "assembled_context": assembled_context,
        }
