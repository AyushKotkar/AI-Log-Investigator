"""
Ingestion pipeline orchestrator.
Ties together extraction → parsing → chunking → embedding → storage.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional
from uuid import uuid4

from app.ingestion.extractor import ZipExtractor
from app.parsing.log_parser import LogParser
from app.parsing.chunker import LogChunker
from app.embeddings.embedder import Embedder
from app.embeddings.qdrant_store import QdrantStore
from app.embeddings.mongo_store import MongoStore
from app.utils.models import IngestionResult
from app.utils.logger import get_logger
from configs.settings import get_settings

logger = get_logger("ingestion.pipeline")


class IngestionPipeline:
    """Orchestrates the full ingestion workflow."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.extractor = ZipExtractor()
        self.parser = LogParser()
        self.chunker = LogChunker(
            chunk_size=self.settings.chunk_size,
            overlap=self.settings.chunk_overlap,
            time_window_minutes=self.settings.time_window_minutes,
        )
        self.embedder = Embedder(model_name=self.settings.embedding_model)
        self.qdrant = QdrantStore(
            host=self.settings.qdrant_host,
            port=self.settings.qdrant_port,
            collection=self.settings.qdrant_collection,
            dimension=self.settings.embedding_dimension,
        )
        self.mongo = MongoStore(
            uri=self.settings.mongodb_uri,
            db_name=self.settings.mongodb_db,
            logs_collection=self.settings.mongodb_collection_logs,
        )

    def run(self, zip_path: str, session_id: Optional[str] = None) -> IngestionResult:
        t0 = time.time()
        session_id = session_id or str(uuid4())
        errors: list[str] = []

        logger.info(f"[{session_id}] Ingestion started for: {zip_path}")

        # Step 1: Extract
        try:
            extracted_files = self.extractor.extract(Path(zip_path), session_id)
        except Exception as e:
            logger.error(f"Extraction failed: {e}")
            return IngestionResult(
                session_id=session_id,
                zip_path=zip_path,
                errors=[str(e)],
                duration_seconds=time.time() - t0,
            )

        extracted_paths = [str(f) for f in extracted_files]
        total_entries = 0
        total_chunks = 0

        # Step 2 & 3: Parse + Chunk + Store per file
        all_entries = []
        for file_path in extracted_files:
            try:
                entries = self.parser.parse_file(file_path, session_id)
                if not entries:
                    continue
                all_entries.extend(entries)
                total_entries += len(entries)
                logger.info(f"  ↳ Parsed {len(entries)} entries from {file_path.name}")
            except Exception as e:
                errors.append(f"Parse error [{file_path}]: {e}")
                logger.warning(f"  ↳ Parse failed: {e}")

        # Step 4: Store all entries in MongoDB
        if all_entries:
            try:
                self.mongo.insert_entries(all_entries)
                logger.info(f"Stored {len(all_entries)} entries in MongoDB")
            except Exception as e:
                errors.append(f"MongoDB error: {e}")
                logger.error(f"MongoDB insert failed: {e}")

        # Step 5: Chunk
        chunks = self.chunker.chunk(all_entries)
        total_chunks = len(chunks)
        logger.info(f"Created {total_chunks} semantic chunks")

        # Step 6: Embed + store in Qdrant
        if chunks:
            try:
                vectors = self.embedder.embed_chunks(chunks)
                self.qdrant.upsert(chunks, vectors)
                logger.info(f"Stored {len(vectors)} vectors in Qdrant")
            except Exception as e:
                errors.append(f"Qdrant error: {e}")
                logger.error(f"Qdrant upsert failed: {e}")

        duration = round(time.time() - t0, 2)
        logger.info(
            f"[{session_id}] Ingestion done in {duration}s | "
            f"Files: {len(extracted_paths)} | Entries: {total_entries} | Chunks: {total_chunks}"
        )

        return IngestionResult(
            session_id=session_id,
            zip_path=zip_path,
            extracted_files=extracted_paths,
            total_log_entries=total_entries,
            total_chunks=total_chunks,
            errors=errors,
            duration_seconds=duration,
        )
