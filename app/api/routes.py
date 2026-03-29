"""
FastAPI REST layer for the RCA system.
Endpoints:
  POST /ingest   - Upload and process a ZIP support package
  POST /query    - Ask a question about an ingested session
  GET  /sessions/{session_id}/report - Get the last report
  GET  /sessions/{session_id}/metrics - Get session metrics
  GET  /health   - Health check
"""
from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.ingestion.pipeline import IngestionPipeline
from app.agent.factory import build_agent
from app.reporting.generator import ReportGenerator
from app.embeddings.mongo_store import MongoStore
from app.correlation.engine import CorrelationEngine
from app.utils.metrics import get_metrics
from configs.settings import get_settings

settings = get_settings()

app = FastAPI(
    title="AI Log Investigator — RCA API",
    description="Root Cause Analysis system for support packages",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory session store (production: use Redis)
_sessions: Dict[str, str] = {}  # session_id → zip_filename
_agents: Dict[str, Any] = {}


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class QueryRequest(BaseModel):
    session_id: str
    question: str
    save_report: bool = False


class FeedbackRequest(BaseModel):
    session_id: str
    question: str
    helpful: bool


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health_check():
    return {"status": "ok", "timestamp": time.time()}


@app.post("/ingest", summary="Upload and ingest a ZIP support package")
async def ingest(file: UploadFile = File(...)):
    if not file.filename.endswith(".zip"):
        raise HTTPException(400, "Only .zip files are accepted.")

    # Save uploaded file to temp location
    tmp_path = Path("tmp_uploads") / f"{uuid4()}_{file.filename}"
    tmp_path.parent.mkdir(parents=True, exist_ok=True)

    content = await file.read()
    tmp_path.write_bytes(content)

    try:
        pipeline = IngestionPipeline()
        result = pipeline.run(str(tmp_path))
        _sessions[result.session_id] = file.filename
        return {
            "session_id": result.session_id,
            "files_extracted": len(result.extracted_files),
            "log_entries": result.total_log_entries,
            "chunks": result.total_chunks,
            "duration_seconds": result.duration_seconds,
            "errors": result.errors,
        }
    except Exception as e:
        raise HTTPException(500, f"Ingestion failed: {e}")
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/query", summary="Query the RCA agent")
async def query_agent(req: QueryRequest):
    if req.session_id not in _agents:
        try:
            _agents[req.session_id] = build_agent(req.session_id)
        except Exception as e:
            raise HTTPException(500, f"Could not build agent: {e}")

    agent = _agents[req.session_id]
    try:
        result = agent.query(req.question)
    except Exception as e:
        raise HTTPException(500, f"Agent error: {e}")

    response: Dict[str, Any] = {
        "query": result.query,
        "answer": result.answer,
        "confidence": result.confidence,
        "response_time_ms": result.response_time_ms,
        "sources": result.sources,
        "session_id": result.session_id,
    }

    if req.save_report:
        try:
            mongo = MongoStore(
                uri=settings.mongodb_uri,
                db_name=settings.mongodb_db,
                logs_collection=settings.mongodb_collection_logs,
            )
            correlator = CorrelationEngine(mongo=mongo)
            reporter = ReportGenerator(
                mongo=mongo, correlator=correlator, output_dir=settings.output_dir
            )
            report_path = reporter.generate(result, metrics=get_metrics().summary())
            response["report_path"] = report_path
        except Exception as e:
            response["report_error"] = str(e)

    return JSONResponse(content=response)


@app.get("/sessions/{session_id}/metrics", summary="Get session query metrics")
async def session_metrics(session_id: str):
    return get_metrics().summary()


@app.post("/feedback", summary="Submit feedback on agent response")
async def submit_feedback(req: FeedbackRequest):
    get_metrics().record_feedback(req.helpful)
    return {"status": "recorded", "helpful": req.helpful}


@app.get("/sessions/{session_id}/correlation", summary="Get correlation analysis")
async def get_correlation(session_id: str):
    try:
        mongo = MongoStore(
            uri=settings.mongodb_uri,
            db_name=settings.mongodb_db,
            logs_collection=settings.mongodb_collection_logs,
        )
        correlator = CorrelationEngine(mongo=mongo)
        result = correlator.correlate(session_id)
        return result
    except Exception as e:
        raise HTTPException(500, str(e))
