"""
MongoDB metadata store.
Stores structured log entries with indexes for fast querying.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pymongo import MongoClient, ASCENDING, DESCENDING, TEXT
from pymongo.collection import Collection

from app.utils.models import ParsedLogEntry
from app.utils.logger import get_logger

logger = get_logger("embeddings.mongo_store")


class MongoStore:
    def __init__(
        self,
        uri: str = "mongodb://localhost:27017",
        db_name: str = "log_investigator",
        logs_collection: str = "structured_logs",
    ) -> None:
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self.logs: Collection = self.db[logs_collection]
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        self.logs.create_index([("session_id", ASCENDING)])
        self.logs.create_index([("timestamp", DESCENDING)])
        self.logs.create_index([("level", ASCENDING)])
        self.logs.create_index([("service", ASCENDING)])
        self.logs.create_index([("message", TEXT)])
        logger.info("MongoDB indexes ensured")

    def insert_entries(self, entries: List[ParsedLogEntry]) -> None:
        if not entries:
            return
        docs = [self._entry_to_doc(e) for e in entries]
        self.logs.insert_many(docs, ordered=False)
        logger.debug(f"Inserted {len(docs)} log entries into MongoDB")

    def _entry_to_doc(self, entry: ParsedLogEntry) -> Dict[str, Any]:
        return {
            "_id": entry.id,
            "session_id": entry.session_id,
            "source_file": entry.source_file,
            "line_number": entry.line_number,
            "raw_line": entry.raw_line,
            "timestamp": entry.timestamp,
            "level": entry.level.value,
            "service": entry.service,
            "message": entry.message,
            "extra": entry.extra,
        }

    def query(
        self,
        session_id: Optional[str] = None,
        level: Optional[str] = None,
        service: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        keyword: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Flexible structured query."""
        filt: Dict[str, Any] = {}
        if session_id:
            filt["session_id"] = session_id
        if level:
            filt["level"] = level.upper()
        if service:
            filt["service"] = {"$regex": service, "$options": "i"}
        if start_time or end_time:
            ts_filt: Dict[str, Any] = {}
            if start_time:
                ts_filt["$gte"] = start_time
            if end_time:
                ts_filt["$lte"] = end_time
            filt["timestamp"] = ts_filt
        if keyword:
            filt["$text"] = {"$search": keyword}

        cursor = self.logs.find(filt).sort("timestamp", ASCENDING).limit(limit)
        results = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            results.append(doc)
        return results

    def get_error_entries(
        self, session_id: str, limit: int = 50
    ) -> List[Dict[str, Any]]:
        return self.query(
            session_id=session_id,
            level="ERROR",
            limit=limit,
        ) + self.query(
            session_id=session_id,
            level="CRITICAL",
            limit=limit,
        )

    def get_services(self, session_id: str) -> List[str]:
        """Return distinct services for a session."""
        return self.logs.distinct("service", {"session_id": session_id, "service": {"$ne": None}})

    def get_timeline(
        self, session_id: str, limit: int = 200
    ) -> List[Dict[str, Any]]:
        return self.query(session_id=session_id, limit=limit)

    def count_by_level(self, session_id: str) -> Dict[str, int]:
        pipeline = [
            {"$match": {"session_id": session_id}},
            {"$group": {"_id": "$level", "count": {"$sum": 1}}},
        ]
        return {doc["_id"]: doc["count"] for doc in self.logs.aggregate(pipeline)}

    def delete_session(self, session_id: str) -> None:
        result = self.logs.delete_many({"session_id": session_id})
        logger.info(f"Deleted {result.deleted_count} entries for session {session_id}")
