"""
Qdrant vector store wrapper.
Handles collection creation, upsert, and hybrid semantic search.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from uuid import uuid4

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.utils.models import LogChunk
from app.utils.logger import get_logger

logger = get_logger("embeddings.qdrant_store")


class QdrantStore:
    def __init__(
        self,
        host: str = "localhost",
        port: int = 6333,
        collection: str = "log_chunks",
        dimension: int = 384,
    ) -> None:
        self.client = QdrantClient(host=host, port=port, timeout=30)
        self.collection = collection
        self.dimension = dimension
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        """Create collection if it doesn't exist."""
        existing = [c.name for c in self.client.get_collections().collections]
        if self.collection not in existing:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=qmodels.VectorParams(
                    size=self.dimension,
                    distance=qmodels.Distance.COSINE,
                ),
            )
            logger.info(f"Created Qdrant collection: {self.collection}")
        else:
            logger.info(f"Using existing Qdrant collection: {self.collection}")

    def upsert(self, chunks: List[LogChunk], vectors: List[List[float]]) -> None:
        """Upsert chunks + their vectors into Qdrant."""
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")

        points = []
        for chunk, vector in zip(chunks, vectors):
            payload = {
                "chunk_id": chunk.id,
                "session_id": chunk.session_id,
                "source_file": chunk.source_file,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "service": chunk.service or "",
                "text": chunk.text[:2000],  # truncate for payload size
                "start_time": chunk.start_time.isoformat() if chunk.start_time else "",
                "end_time": chunk.end_time.isoformat() if chunk.end_time else "",
                "has_errors": chunk.metadata.get("has_errors", False),
                "services": chunk.metadata.get("services", []),
            }
            points.append(
                qmodels.PointStruct(
                    id=str(uuid4()),
                    vector=vector,
                    payload=payload,
                )
            )

        # Batch upsert in chunks of 100
        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            self.client.upsert(collection_name=self.collection, points=batch)

        logger.info(f"Upserted {len(points)} vectors to Qdrant")

    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        session_id: Optional[str] = None,
        filter_errors_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Semantic search with optional session/error filters."""
        conditions = []
        if session_id:
            conditions.append(
                qmodels.FieldCondition(
                    key="session_id",
                    match=qmodels.MatchValue(value=session_id),
                )
            )
        if filter_errors_only:
            conditions.append(
                qmodels.FieldCondition(
                    key="has_errors",
                    match=qmodels.MatchValue(value=True),
                )
            )

        query_filter = qmodels.Filter(must=conditions) if conditions else None

        results = self.client.search(
            collection_name=self.collection,
            query_vector=query_vector,
            limit=top_k,
            query_filter=query_filter,
            with_payload=True,
        )

        return [
            {
                "score": r.score,
                "source_file": r.payload.get("source_file", ""),
                "start_line": r.payload.get("start_line", 0),
                "end_line": r.payload.get("end_line", 0),
                "service": r.payload.get("service", ""),
                "text": r.payload.get("text", ""),
                "start_time": r.payload.get("start_time", ""),
                "end_time": r.payload.get("end_time", ""),
                "has_errors": r.payload.get("has_errors", False),
                "session_id": r.payload.get("session_id", ""),
            }
            for r in results
        ]

    def keyword_search(
        self,
        keyword: str,
        session_id: Optional[str] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """Full-text keyword scroll (fallback for hybrid search)."""
        conditions = [
            qmodels.FieldCondition(
                key="text",
                match=qmodels.MatchText(text=keyword),
            )
        ]
        if session_id:
            conditions.append(
                qmodels.FieldCondition(
                    key="session_id",
                    match=qmodels.MatchValue(value=session_id),
                )
            )

        results, _ = self.client.scroll(
            collection_name=self.collection,
            scroll_filter=qmodels.Filter(must=conditions),
            limit=top_k,
            with_payload=True,
        )

        return [
            {
                "score": 1.0,
                "source_file": r.payload.get("source_file", ""),
                "start_line": r.payload.get("start_line", 0),
                "end_line": r.payload.get("end_line", 0),
                "service": r.payload.get("service", ""),
                "text": r.payload.get("text", ""),
                "start_time": r.payload.get("start_time", ""),
                "end_time": r.payload.get("end_time", ""),
                "has_errors": r.payload.get("has_errors", False),
                "session_id": r.payload.get("session_id", ""),
            }
            for r in results
        ]

    def delete_by_session(self, session_id: str) -> None:
        self.client.delete(
            collection_name=self.collection,
            points_selector=qmodels.FilterSelector(
                filter=qmodels.Filter(
                    must=[
                        qmodels.FieldCondition(
                            key="session_id",
                            match=qmodels.MatchValue(value=session_id),
                        )
                    ]
                )
            ),
        )
        logger.info(f"Deleted Qdrant vectors for session {session_id}")
