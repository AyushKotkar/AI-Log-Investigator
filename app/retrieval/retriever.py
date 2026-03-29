"""
Hybrid retriever combining Qdrant semantic search + MongoDB keyword/metadata queries.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.embeddings.embedder import Embedder
from app.embeddings.qdrant_store import QdrantStore
from app.embeddings.mongo_store import MongoStore
from app.utils.logger import get_logger

logger = get_logger("retrieval.retriever")


class HybridRetriever:
    """Combines semantic vector search with structured metadata queries."""

    def __init__(
        self,
        embedder: Embedder,
        qdrant: QdrantStore,
        mongo: MongoStore,
        top_k: int = 5,
    ) -> None:
        self.embedder = embedder
        self.qdrant = qdrant
        self.mongo = mongo
        self.top_k = top_k

    def retrieve(
        self,
        query: str,
        session_id: Optional[str] = None,
        filter_errors: bool = False,
        use_keyword: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid retrieval:
        1. Semantic search via Qdrant
        2. Keyword scroll via Qdrant full-text
        3. Merge + deduplicate by source_file + start_line
        """
        query_vec = self.embedder.embed_query(query)

        # Semantic results
        semantic = self.qdrant.search(
            query_vector=query_vec,
            top_k=self.top_k,
            session_id=session_id,
            filter_errors_only=filter_errors,
        )

        # Keyword results
        keyword_hits: List[Dict] = []
        if use_keyword:
            # Extract salient words
            words = [w for w in query.split() if len(w) > 3][:3]
            for word in words:
                hits = self.qdrant.keyword_search(
                    keyword=word,
                    session_id=session_id,
                    top_k=self.top_k,
                )
                keyword_hits.extend(hits)

        # Merge + deduplicate
        seen = set()
        merged: List[Dict] = []
        for doc in semantic + keyword_hits:
            key = (doc["source_file"], doc["start_line"])
            if key not in seen:
                seen.add(key)
                merged.append(doc)

        # Sort by score descending
        merged.sort(key=lambda x: x.get("score", 0), reverse=True)
        return merged[: self.top_k * 2]

    def retrieve_errors(self, session_id: str) -> List[Dict[str, Any]]:
        """Retrieve all error/critical entries via MongoDB."""
        return self.mongo.get_error_entries(session_id)

    def get_timeline(self, session_id: str) -> List[Dict[str, Any]]:
        return self.mongo.get_timeline(session_id)

    def get_services(self, session_id: str) -> List[str]:
        return self.mongo.get_services(session_id)
