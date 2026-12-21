# NL2SQL Enterprise — Natural Language to SQL Generator

**Query any SQLite or relational database in plain English. Powered by a 6-Stage Corrective RAG (CRAG) Knowledge Engine, Two-Tier SQL Critic, Real-Time SSE Streaming, and Multi-Model AI (Groq + Mistral).**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Next.js](https://img.shields.io/badge/Next.js-14-black)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141+-blue)](https://fastapi.tiangolo.com/)
[![LangChain](https://img.shields.io/badge/LangChain-1.3+-green)](https://www.langchain.com/)
[![Models](https://img.shields.io/badge/Models-Groq%20%7C%20Mistral%20AI-purple)]()
[![RAG](https://img.shields.io/badge/RAG-6--Stage%20CRAG-orange)]()
[![Tests](https://img.shields.io/badge/Tests-121%20Passing-brightgreen)]()
[![CI](https://github.com/rehaan1203/nl2sql/actions/workflows/ci.yml/badge.svg)](https://github.com/rehaan1203/nl2sql/actions/workflows/ci.yml)

---

## 🎥 Live Demo

> *Real-time 6-Stage CRAG milestone streaming (`NeuralLoader`) + interactive SQL, DataTable & Chart visualizations.*

![NL2SQL Live Demo](frontend/public/demo.jpg)

---

## ✨ Key Capabilities

### 6-Stage Corrective RAG (CRAG) Knowledge Engine
- **Stage 0 — Multi-Tenant Semantic Vector Cache**: Sub-5ms cosine-similarity deduplication partitioned by database hash (`db_context`), with automatic invalidation on DDL mutations.
- **Stage 1 — HySE Query Expansion**: Domain synonym expansion and hypothetical SQL skeleton generation.
- **Stage 2 — Hybrid Schema Retrieval**: Reciprocal Rank Fusion (RRF) combining lexical **BM25** matching with dense vector similarity (**ChromaDB** + HuggingFace / deterministic embeddings).
- **Stage 3 — SchemaGraph DAG Join Discovery**: Zero-latency foreign-key dependency traversal and multi-hop junction resolution.
- **Stage 4 — Contextual Schema Compression**: Token-budgeted column pruning and bounded sample-value injection (`<= 4,000` chars).
- **Stage 5 — CRAG Confidence Evaluator**: Retrieval sufficiency scoring before SQL synthesis.

### AI Orchestration, Safety & Real-Time UX
- **Multi-Model AI Hierarchy**: Ultra-fast primary inference via **Groq** (`llama-3.3-70b-versatile`) with **Mistral AI** (`mistral-small-latest` / `codestral-latest`) fallback and `tenacity` exponential-backoff retries.
- **Two-Tier SQL Critic & Self-Healing**: Tier 1 AST safety verification + Tier 2 `EXPLAIN QUERY PLAN` dry-run validation before execution.
- **Real-Time SSE Streaming (`/api/v1/query/stream`)**: Streams granular pipeline milestones (`cache_check` $\rightarrow$ `hyse_expand` $\rightarrow$ `schema_retrieve` $\rightarrow$ `join_resolve` $\rightarrow$ `context_compress` $\rightarrow$ `crag_evaluate` $\rightarrow$ `sql_generate` $\rightarrow$ `critic_validate` $\rightarrow$ `execution_complete`) directly to the **NeuralLoader** UI.
- **Custom Database Uploads & Session Isolation**: Upload `.db`, `.sqlite`, or `.sqlite3` files with Redis-backed multi-session isolation, dynamic CRAG re-indexing, and safe Windows SQLite engine disposal.
- **Interactive Visualizations & Export**: Sortable data tables, auto-detected Chart.js/Recharts visualizations, interactive SQL editor, schema DAG viewer, and PNG/CSV/JSON export.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    UI["Next.js 14 Frontend<br/>(NeuralLoader + Contexts)"] -->|SSE / REST| API["FastAPI Backend<br/>(app/api/routes)"]
    API --> Cache["Stage 0: Semantic Cache<br/>(Partitioned by DB Hash)"]
    Cache -->|Miss| CRAG["Stages 1-5: 6-Stage CRAG<br/>(HySE + BM25/Dense + DAG + Compressor)"]
    CRAG --> LLM["Multi-Model AI Client<br/>(Groq Primary / Mistral Specialist)"]
    LLM --> Critic["Two-Tier SQL Critic<br/>(AST + EXPLAIN Dry-Run)"]
    Critic --> Exec["SafeExecutor<br/>(Sandboxed SQLite Execution)"]
```

---

## 📁 Project Structure

```text
nl2sql/
├── backend/
│   ├── .env / .env.example          # Runtime secrets & configuration template
│   ├── pytest.ini                   # Hermetic test runner config (`-m "not live"`)
│   ├── pyproject.toml               # Python project metadata & tool settings
│   ├── database/                    # Default SQLite DB, schema.sql, seed.sql & setup_db.py
│   ├── app/                         # Canonical FastAPI application package
│   │   ├── main.py                  # FastAPI entrypoint & lifespan (`uvicorn app.main:app`)
│   │   ├── config.py                # Centralized Pydantic Settings
│   │   ├── api/                     # HTTP & SSE presentation layer (`deps.py` + `routes/`)
│   │   ├── ai/                      # LLM client, stream orchestrator, SQL critic & agents
│   │   ├── rag/                     # 6-Stage CRAG engine, ChromaDB vector store & semantic cache
│   │   ├── services/                # SafeExecutor, SQLValidator, SchemaManager & RedisClient
│   │   ├── models/                  # Pydantic API contracts & normalized error types
│   │   ├── prompts/                 # Modular versioned prompt templates
│   │   ├── middleware/              # Request timing, metrics & session middleware
│   │   └── utils/                   # Logging, metrics, performance & token tracking
│   └── tests/                       # 121 hermetic unit, RAG, security & integration tests
│
├── frontend/
│   ├── .env                         # Frontend environment configuration
│   ├── jsconfig.json                # `@/*` path aliasing mapped to `src/*`
│   ├── next.config.js               # Next.js 14 compiler & build configuration
│   ├── tailwind.config.js           # Tailwind CSS design tokens
│   ├── public/                      # Static assets (`favicon.svg`)
│   └── src/                         # Isolated React / Next.js source tree
│       ├── app/                     # Next.js App Router (`layout.jsx`, `page.jsx`, `providers.jsx`)
│       ├── components/              # Domain-driven UI components
│       │   ├── query/               # QueryInput, QuerySuggestions, UploadDatabase, DatabaseManager
│       │   ├── results/             # ResultsPanel, DataTable, EnhancedChartView, SQLEditor, ExportButton
│       │   ├── layout/              # SchemaExplorer, SchemaGraphViewer, QueryHistory, ChatContainer
│       │   └── shared/              # NeuralLoader, ToastProvider, ErrorDisplay, Tooltip & skeletons/
│       ├── context/                 # Global state (`DatabaseContext.jsx`, `QueryContext.jsx`)
│       ├── hooks/                   # Custom hooks (`useKeyboardShortcuts`, `useToast`, `useWindowSize`)
│       ├── lib/                     # Unified REST + SSE client (`api-client.js`, `api.js`, `streamClient.js`)
│       └── utils/                   # Pure utilities (`cn.js`, `timeUtils.js`)
│
├── .gitignore
├── requirements.txt                 # Python dependencies
└── README.md
```

---

## 🚀 Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/rehaan1203/nl2sql.git
cd nl2sql

# 2. Backend setup
python -m venv venv
source venv/Scripts/activate  # On Linux/macOS: source venv/bin/activate
pip install -r requirements.txt

cd backend
cp .env.example .env
# Edit backend/.env with your GROQ_API_KEY and/or MISTRAL_API_KEY
uvicorn app.main:app --reload

# 3. Frontend setup (in a new terminal)
cd frontend
npm install
npm run dev

# 4. Open http://localhost:3000 in your browser
```

---

## 🔧 Environment Variables

All backend settings are validated at startup via `pydantic-settings` in [backend/app/config.py](backend/app/config.py) (see [backend/.env.example](backend/.env.example) for the full list):

| Variable | Description | Default |
| :--- | :--- | :--- |
| `GROQ_API_KEY` | Primary ultra-fast inference API key (Groq) | Optional (falls back cleanly) |
| `GROQ_MODEL` | Primary Groq model | `llama-3.3-70b-versatile` |
| `MISTRAL_API_KEY` | Secondary SQL specialist API key (Mistral AI) | Optional |
| `AI_MODEL` | Mistral / SQL reasoning model | `mistral-small-latest` |
| `DATABASE_URL` | Primary SQLite (or PostgreSQL) connection URL | `sqlite:///./database/nl2sql.db` |
| `RAG_EMBEDDING_PROVIDER` | Embedding strategy (`deterministic`, `local_hf`, `cloud_mistral`) | `deterministic` |
| `RAG_ENABLE_CRAG` | Enable 6-Stage CRAG evaluation & grading | `true` |
| `CRITIC_ENABLED` | Enable Two-Tier SQL Critic & self-healing | `true` |
| `REDIS_HOST` / `REDIS_PORT` | Redis server for sessions & caching (auto-falls back to in-memory) | `localhost` / `6379` |
| `QUERY_TIMEOUT_SECONDS` | SQL execution timeout | `10` |
| `MAX_FILE_SIZE_MB` | Maximum uploaded SQLite file size | `50` |
| `CORS_ORIGINS` | Allowed frontend origins | `["http://localhost:3000"]` |

---

## 📚 API Documentation

- **Interactive Swagger UI**: `http://localhost:8000/docs` (when backend is running)
- **Markdown Reference**: [backend/docs/API.md](backend/docs/API.md)

---

## 🧪 Testing & Verification

```bash
# Backend hermetic unit, RAG, security & integration suite (121 tests)
cd backend
../venv/Scripts/python -m pytest tests/ -v

# Frontend production build check
cd frontend
npm run build
```

---

## 📄 License

MIT License — see `LICENSE` for details.
