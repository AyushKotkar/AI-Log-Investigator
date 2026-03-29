"""
Embedding wrapper using sentence-transformers.
Converts LogChunk text into float vectors.
"""
from __future__ import annotations

from typing import List

from sentence_transformers import SentenceTransformer

from app.utils.models import LogChunk
from app.utils.logger import get_logger

logger = get_logger("embeddings.embedder")


class Embedder:
    """Wraps a SentenceTransformer model for batch embedding."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        logger.info(f"Loading embedding model: {model_name}")
        self.model = SentenceTransformer(model_name)
        self.dimension = self.model.get_sentence_embedding_dimension()
        logger.info(f"Embedding dimension: {self.dimension}")

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Embed a list of strings. Returns list of float vectors."""
        if not texts:
            return []
        vectors = self.model.encode(texts, show_progress_bar=False, batch_size=32)
        return [v.tolist() for v in vectors]

    def embed_chunks(self, chunks: List[LogChunk]) -> List[List[float]]:
        """Embed all chunks by their .text field."""
        texts = [c.text for c in chunks]
        return self.embed_texts(texts)

    def embed_query(self, query: str) -> List[float]:
        """Embed a single query string."""
        return self.embed_texts([query])[0]
