# 🚀 DocIntel-Cloud: Enterprise Document Intelligence & Multi-Document RAG Pipeline

> **A production-grade, end-to-end cloud-native RAG microservice architected for AI Engineers & Data Engineers**
---

## 🎯 1. Project Overview & Objectives
DocIntel-Cloud automates the ingestion, semantic indexing, and multi-document question answering of enterprise PDF documents (research papers, financial reports, legal contracts, technical manuals):
- **Automated Ingestion & Sanitization Pipeline**: Persists raw PDFs in S3-compatible object storage (MinIO), streams them in memory (`BytesIO`), and strips corrupted UTF-8 NUL/control bytes (`\x00`) before database insertion.
- **Context-Preserving Chunking**: Implements a configurable sliding-window chunker with token/word overlap to preserve cross-boundary semantic context.
- **Native 768D Embeddings & HNSW Vector Indexing**: Uses a lazy-loaded singleton `intfloat/multilingual-e5-base` (native 768-dim, English + Vietnamese) with multi-tier fallbacks (Ollama → Gemini → Mock), indexed in **PostgreSQL 16 + `pgvector`** via **HNSW (`m=16, ef_construction=64, vector_cosine_ops`)**.
- **Async Redis Query Caching**: Caches semantic search and RAG QA responses with automatic namespace invalidation on new document uploads and graceful degradation if Redis is unavailable.
- **Multi-Document Contextual QA (RAG)**: Synthesizes grounded comparative answers using **Google Gemini / Groq (Llama 3.1)** with **clickable source citations** and cosine relevance scores.

---

## 🏗️ 2. System Architecture

```text
                                 [Web Dashboard / API Clients]
                                               │
                                               ▼ (HTTP REST / JSON)
                        ┌──────────────────────────────────────────────────────┐
                        │   FastAPI Async Gateway (Uvicorn + Pydantic v2)      │
                        │   - POST /api/v1/documents/upload  (Ingest & Index)  │
                        │   - POST /api/v1/documents/search  (Vector Search)   │
                        │   - POST /api/v1/qa/query          (Multi-Doc RAG)   │
                        └──────┬───────────────────┬──────────────────┬────────┘
                               │                   │                  │
                               ▼                   ▼                  ▼
                     ┌──────────────────┐  ┌───────────────┐  ┌──────────────────────────┐
                     │  MinIO Storage   │  │  Redis Cache  │  │ PostgreSQL 16 + pgvector │
                     │ (S3-Compatible)  │  │ (Async TTL +  │  │ - documents / chunks     │
                     │ - Raw PDF binary │  │  Invalidation)│  │ - HNSW Cosine Index      │
                     └──────────────────┘  └───────────────┘  └──────────────────────────┘
                                                                          ▲
                                                                          │ (768D Vectors)
                                                              ┌───────────┴──────────────┐
                                                              │ Embedding & LLM Engine   │
                                                              │ - multilingual-e5-base   │
                                                              │ - Gemini Flash / Groq    │
                                                              └──────────────────────────┘
```

---

## 🛠️ 3. Tech Stack Specification

| Component | Technology | Rationale & Architectural Decisions |
|---|---|---|
| **API Framework** | FastAPI (Python 3.11, AsyncIO, Pydantic v2) | Asynchronous runtime optimized for I/O-bound database, object storage, and LLM calls. |
| **Object Storage** | MinIO (`boto3` S3 API) | S3-compatible binary storage with in-memory `BytesIO` streaming for zero-code AWS S3 migration. |
| **Database & Vector Store** | PostgreSQL 16 + `pgvector` (HNSW Index) | Unified relational & vector store via SQLAlchemy 2.0 + `asyncpg` connection pooling. |
| **Caching Layer** | Redis (`redis.asyncio`) | SHA-256 keyed JSON caching for Search & QA with automatic invalidation on document ingestion. |
| **Embedding Engine** | `sentence-transformers` (`intfloat/multilingual-e5-base`) | Native 768-dim bilingual (EN/VI) offline CPU inference with lazy singleton loading & E5 query/passage prefixes. |
| **LLM RAG Engine** | Google Gemini 1.5 Flash / Groq (Llama 3.1) | Multi-provider resilient fallback chain with low-temperature grounded synthesis and source citation tracing. |
| **Containerization** | Docker (Multi-Stage) & Docker Compose | Lean `python:3.11-slim` production runtime executing as non-root `appuser` (UID 1000). |
| **CI/CD Pipeline** | GitHub Actions & GHCR | Automated Ruff linting, Pytest suites against live `pgvector`, Redis & MinIO, and GHCR image publishing. |

---

## ⚡ 4. Quick Start Guide (Local Setup)

### Step 1: Configure Environment Variables
```bash
# Windows (PowerShell / CMD):
copy .env.example .env

# Linux / macOS:
cp .env.example .env
```
Open `.env` and fill in your `GEMINI_API_KEY` or `GROQ_API_KEY`.

### Step 2: Spin Up Infrastructure Containers
```bash
docker compose up -d --build
```
Services started:
* **FastAPI Gateway & Web UI**: `http://localhost:8000` (Swagger Docs: `http://localhost:8000/docs`)
* **MinIO Console**: `http://localhost:9001` (`minioadmin` / `minioadmin`)
* **PostgreSQL (`pgvector`)**: Port `5432` (`docintel`)
* **Redis Cache**: Port `6379`

*(Alternatively, to run FastAPI locally outside Docker with hot-reload:)*
```powershell
pip install -r requirements.txt
$env:PYTHONPATH="src"
python -m uvicorn src.api.main:app --reload --port 8000
```

---

## 📡 5. API Reference & Usage

Interactive OpenAPI documentation is live at **`http://localhost:8000/docs`**.

### 1. Ingest Document (`POST /api/v1/documents/upload`)
```bash
curl -X POST "http://localhost:8000/api/v1/documents/upload" \
  -F "file=@path/to/your/document.pdf"
```

### 2. Semantic Search (`POST /api/v1/documents/search`)
```bash
curl -X POST "http://localhost:8000/api/v1/documents/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "model architecture and benchmark results", "top_k": 5}'
```

### 3. Contextual RAG QA (`POST /api/v1/qa/query`)
```bash
curl -X POST "http://localhost:8000/api/v1/qa/query" \
  -H "Content-Type: application/json" \
  -d '{"question": "So sánh kiến trúc và hiệu năng của các mô hình trong tài liệu?", "top_k": 8}'
```

---

## 📊 6. Performance Benchmarking

Run the built-in benchmark script after uploading sample PDFs to measure **Cold Search** (Embedding + `pgvector` HNSW) vs. **Warm Search** (Redis Cache Hit):
```bash
python scripts/benchmark.py
```
The script automatically outputs a Markdown summary table (Avg, P50, P95, P99 latency, Throughput, and Redis speedup factor). Measured locally on Docker Desktop (CPU-only `intfloat/multilingual-e5-base`, 20 sequential requests per scenario, 100% success rate):

| Scenario | Avg Latency | P50 | P95 | P99 | Throughput |
|---|---:|---:|---:|---:|---:|
| **Cold Search (Embedding + pgvector HNSW)** | 70.23 ms | 61.23 ms | 136.12 ms | 136.55 ms | 14.24 req/s |
| **Warm Search (Redis Cache Hit)** | 12.37 ms | 8.73 ms | 28.46 ms | 28.54 ms | 80.82 req/s |

> ⚡ **Result:** Async Redis caching achieved a **5.7x speedup** (**82.4% average latency reduction**, increasing throughput from **14.24** to **80.82 req/s**).

---

## 🧪 7. Automated Testing

Run the full unit & integration test suite via `pytest`:
```powershell
$env:PYTHONPATH="src"
pytest -v
```
Test coverage verifies:
* Sliding-window chunking with configurable overlap boundaries (`tests/test_chunking.py`).
* UTF-8 NUL (`\x00`) and ASCII control-byte sanitization (`tests/test_chunking.py`).
* Redis cache key determinism, namespace isolation, and graceful degradation (`tests/test_cache.py`).
* Multi-document RAG citation prompt formatting & E5 query/passage prefixing (`tests/test_llm_prompt.py`).
* FastAPI root content negotiation and health check endpoints (`tests/test_api.py`).

---

## 🚀 8. Release Notes & Changelog

### 🌟 [v2.1.0] - Performance & Production Hardening
- Integrated **Async Redis Caching** (`src/services/cache.py`) for `/search` and `/qa/query` with automatic cache invalidation on PDF upload and graceful degradation.
- Upgraded local embedding engine to native 768-dim **`intfloat/multilingual-e5-base`** (EN/VI) with lazy-loaded shared singleton architecture and E5 `query:` / `passage:` prefixes.
- Enhanced `scripts/benchmark.py` to compare Cold (`pgvector` HNSW) vs. Warm (Redis Cache Hit) latency and throughput.
- Expanded `pytest` suite (`test_cache.py`, `test_llm_prompt.py`) and added Redis service to GitHub Actions CI.

### 🌟 [v2.0.0] - Multi-Document RAG Pro Edition
- Multi-Document Comparative RAG with dynamic Top-K slider (3–25 chunks) and Markdown table synthesis.
- Interactive Dark Mode Web UI with drag-and-drop PDF upload and clickable source citation modal.
- UTF-8 NUL byte (`\x00`) stripping, MinIO S3-compatible storage, and multi-stage non-root Docker + GHCR CI/CD.

### 📦 [v1.0.0] - Initial Enterprise Pipeline Release
- Core end-to-end RAG architecture with FastAPI, PostgreSQL `pgvector` HNSW cosine indexing, and MinIO storage.

---

## ⚖️ 9. License
Distributed under the **MIT License**. See `LICENSE` for details.
