"""
Agent factory — builds the full agent stack from a session_id.
"""
from __future__ import annotations

from app.agent.rca_agent import RCAAgent
from app.embeddings.embedder import Embedder
from app.embeddings.qdrant_store import QdrantStore
from app.embeddings.mongo_store import MongoStore
from app.retrieval.retriever import HybridRetriever
from app.correlation.engine import CorrelationEngine
from configs.settings import get_settings


def build_agent(session_id: str) -> RCAAgent:
    """Construct and return an RCAAgent for the given session."""
    settings = get_settings()

    embedder = Embedder(model_name=settings.embedding_model)
    qdrant = QdrantStore(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
        collection=settings.qdrant_collection,
        dimension=settings.embedding_dimension,
    )
    mongo = MongoStore(
        uri=settings.mongodb_uri,
        db_name=settings.mongodb_db,
        logs_collection=settings.mongodb_collection_logs,
    )
    retriever = HybridRetriever(embedder=embedder, qdrant=qdrant, mongo=mongo)
    correlator = CorrelationEngine(mongo=mongo)

    return RCAAgent(
        retriever=retriever,
        mongo=mongo,
        correlator=correlator,
        session_id=session_id,
    )
