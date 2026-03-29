# 🔍 AI Log Investigator — Root Cause Analysis System

An AI-powered, production-grade Root Cause Analysis (RCA) engine for debugging support packages. Drop in a ZIP file, ask natural language questions, and get detailed incident analysis powered by **Gemini**, **Qdrant**, and **MongoDB**.

---

## 🏗️ System Architecture

```
Support Package (ZIP)
        │
        ▼
┌─────────────────────────────────────────────────────────┐
│                  INGESTION PIPELINE                     │
│  ZipExtractor → LogParser → LogChunker → Embedder      │
└───────────────────┬────────────────────┬────────────────┘
                    │                    │
                    ▼                    ▼
          ┌─────────────────┐  ┌──────────────────┐
          │   MongoDB        │  │   Qdrant (Vecs)  │
          │  Structured Logs │  │  Semantic Chunks │
          └────────┬────────┘  └────────┬─────────┘
                   │                    │
                   └──────────┬─────────┘
                              ▼
              ┌───────────────────────────────┐
              │     AGENTIC RAG PIPELINE       │
              │                               │
              │  ┌─────────────────────────┐  │
              │  │   Gemini (ReAct Agent)  │  │
              │  └──────────┬──────────────┘  │
              │             │ uses            │
              │  ┌──────────▼──────────────┐  │
              │  │  • log_search_tool      │  │
              │  │  • metadata_query_tool  │  │
              │  │  • correlation_tool     │  │
              │  └─────────────────────────┘  │
              └───────────────────────────────┘
                              │
                              ▼
              ┌───────────────────────────────┐
              │   REPORT GENERATOR            │
              │   output/report_<ts>.txt      │
              └───────────────────────────────┘
                              │
                    ┌─────────┴──────────┐
                    ▼                    ▼
            ┌──────────────┐   ┌──────────────────┐
            │   CLI Loop   │   │   FastAPI /query  │
            └──────────────┘   └──────────────────┘
```

### Components

| Component | Role | Technology |
|---|---|---|
| ZipExtractor | Recursive archive expansion | Python `zipfile` |
| LogParser | Multi-format log normalisation | Regex, chardet, dateutil |
| LogChunker | Semantic + time-window chunking | Custom engine |
| Embedder | Log text → vectors | `sentence-transformers` |
| QdrantStore | Vector storage + hybrid search | Qdrant |
| MongoStore | Structured log metadata | MongoDB |
| HybridRetriever | Semantic + keyword fusion | Custom |
| CorrelationEngine | Causal chain + anomaly detection | Custom |
| RCAAgent | ReAct reasoning agent | LangChain + Gemini |
| ReportGenerator | Structured RCA report | Jinja2-style templating |
| FastAPI | REST API layer | FastAPI |
| CLI | Interactive terminal | Click + Rich |

---

## 📁 Project Structure

```
AI Log Investigator/
├── app/
│   ├── ingestion/       # ZIP extraction + pipeline orchestration
│   ├── parsing/         # Log parser + chunker
│   ├── embeddings/      # Embedder, Qdrant store, MongoDB store
│   ├── retrieval/       # Hybrid retriever
│   ├── agent/           # RCA agent, tools, factory
│   ├── correlation/     # Causal chain + anomaly detection
│   ├── reporting/       # Report generation
│   ├── cli/             # Interactive CLI
│   ├── api/             # FastAPI routes
│   └── utils/           # Models, logger, metrics
├── configs/             # Pydantic settings
├── tests/
│   ├── sample_data/     # Sample log files + support ZIP
│   ├── test_parser.py
│   ├── test_chunker.py
│   ├── test_correlation.py
│   └── test_ingestion.py
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml
├── output/              # Generated reports
├── main.py              # Entry point
├── requirements.txt
├── .env                 # Environment variables
└── README.md
```

---

## ⚡ Quick Start

### Prerequisites

- Python 3.11+
- Docker + Docker Compose
- Gemini API Key

### 1. Clone & Configure

```bash
cd "d:\AI Log Investigator"
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY (already set)
```

### 2. Start Infrastructure

```bash
# Start Qdrant + MongoDB via Docker
cd docker
docker-compose up -d qdrant mongodb
```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 4. Generate Sample Support Package

```bash
python tests/create_sample_zip.py
```

### 5. Run the CLI

```bash
python main.py --input tests/sample_data/support_package.zip
```

### 6. Start the API (optional)

```bash
python main.py --api
# Visit http://localhost:8000/docs
```

---

## 💻 CLI Usage

```bash
# Basic usage
python main.py --input support_package.zip

# Auto-save report after every response
python main.py --input support_package.zip --report

# Resume existing session (skip ingestion)
python main.py --input dummy.zip --session <session-id> --skip-ingestion
```

### Interactive Commands

| Command | Description |
|---|---|
| `<question>` | Ask any question about the logs |
| `report` | Generate and save a report for the next question |
| `metrics` | View session performance metrics |
| `exit` / `quit` | Exit the program |
| `y` / `n` | Provide feedback on the last response |

---

## 🌐 API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `POST` | `/ingest` | Upload ZIP, returns session_id |
| `POST` | `/query` | Query the RCA agent |
| `POST` | `/feedback` | Submit helpfulness feedback |
| `GET` | `/sessions/{id}/metrics` | Query performance metrics |
| `GET` | `/sessions/{id}/correlation` | Correlation analysis |

### Example API Usage

```bash
# 1. Ingest
curl -X POST http://localhost:8000/ingest \
  -F "file=@support_package.zip"
# → {"session_id": "abc123", ...}

# 2. Query
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"session_id": "abc123", "question": "Why did the system crash?", "save_report": true}'
```

---

## 🧪 Sample Queries

After loading the sample support package, try these:

```
Why did the system crash?
What caused the payment failures?
Which service failed first?
Show me all critical errors and their timeline
What is the root cause of the database outage?
Are there any correlations between service failures?
How did the OOM event affect other services?
```

---

## 🐳 Full Docker Deployment

```bash
cd docker
docker-compose up --build
```

This starts:
- **app** on port `8000`
- **qdrant** on port `6333`
- **mongodb** on port `27017`

---

## 🧪 Running Tests

```bash
# Run all tests (no external services needed)
pytest tests/ -v

# Run specific test file
pytest tests/test_parser.py -v
pytest tests/test_correlation.py -v
```

---

## ⚙️ Design Decisions

### Why sentence-transformers over OpenAI embeddings?
- Works **offline** with no API cost
- `all-MiniLM-L6-v2` is fast and produces strong 384-dim embeddings
- OpenAI can be swapped in by changing `EMBEDDING_MODEL` in `.env`

### Why time-window chunking?
- Log entries within the same time window (5 min default) are semantically related
- Preserves temporal context that a fixed-size chunker would break
- Falls back to sliding-window when timestamps are absent

### Why ReAct over simple RAG?
- **Reasoning + Acting**: The agent decides *which tool* to use per step
- Correlation analysis is triggered automatically before making conclusions
- Agent can perform multi-hop reasoning (e.g., auth failure → redis → check system logs)

### Why hybrid search (semantic + keyword)?
- Semantic search finds conceptually similar logs even with different wording
- Keyword search catches exact error codes, stack trace fragments, and UUIDs
- Merging both maximises recall
