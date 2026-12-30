# 🏙️ KSA Real Estate Investment Agent

> An enterprise-grade, multi-agent AI pipeline that ingests unstructured
> real estate listing data from the Riyadh, Saudi Arabia market,
> normalizes it against a strict investment schema, runs quantitative
> analysis to surface undervalued assets, flags regulatory compliance
> risks under Saudi (REGA) rules, and delivers structured investment-grade
> due diligence reports — autonomously.

Built as a cornerstone portfolio project targeting **senior AI Engineering
roles in the GCC region**. Every architectural decision reflects
production engineering standards: strict typing, structured logging,
custom exception hierarchies, deterministic quantitative tooling,
and a fully containerized async deployment pipeline.

---

## 📋 Table of Contents

- [Problem Statement](#-problem-statement)
- [Solution Overview](#-solution-overview)
- [System Architecture](#-system-architecture)
- [Agent Topology](#-agent-topology)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Build Status](#-build-status)
- [Quick Start](#-quick-start)
- [API Reference](#-api-reference)
- [Evaluation Suite](#-evaluation-suite)
- [Deployment](#-deployment)
- [Engineering Decisions](#-engineering-decisions)
- [Roadmap](#-roadmap)

---

## 🎯 Problem Statement

Riyadh's real estate market is **informationally inefficient**:

- Listing data is fragmented across multiple Arabic and English platforms
- Prices for comparable properties vary wildly with no benchmark reference
- Regulatory risks (advertisement licences, Waqf properties, non-Saudi
  ownership zones) are buried in unstructured listing text
- No retail investor has the analytical infrastructure to identify
  genuinely undervalued assets before institutional buyers do

**What currently happens without this system:**

| Step | Manual Process | Time Cost |
|------|---------------|-----------|
| Data collection | Visit 3-4 websites separately | 2-3 hours |
| Price comparison | Manual SAR/sqft vs SAR/m² conversion | 1 hour |
| Benchmarking | No district-level reference available | N/A |
| Compliance check | Read individual listing fine print | 2-4 hours |
| Decision | Gut feel + agent recommendation | Unreliable |

**Total: 6-8 hours of manual work per analysis cycle, with high error rate.**

---

## 💡 Solution Overview

An autonomous 4-agent AI pipeline that transforms fragmented,
bilingual, unstructured Riyadh real estate data into investment-grade
due diligence reports in minutes.

NPUT:  "Analyze the villa and apartment market in Olaya and KAFD"

│

▼

┌───────────────────────────────────────────────────────┐

│            KSA Real Estate Investment Agent            │

│                                                       │

│  Sourcing → Cleaning → Analysis → Risk → Report      │

└───────────────────────────────────────────────────────┘

│

▼

OUTPUT: Structured investment report with:

✅ District price benchmarks (SAR/m²)

✅ Undervalued listings (≥ 20% below the district median, decided in code)

✅ REGA advertisement-licence reminder (licence numbers kept as text, not verified)

✅ Waqf property warnings

✅ Non-Saudi ownership zone note (per-district status: unverified)

✅ Statistical outlier detection (fraud indicators)


**Business Value:** 6-8 hours of manual analyst work → under 5 minutes.

---

## 🏛️ System Architecture

### High-Level Architecture

┌─────────────────────────────────────────────────────────────┐

│                    CLIENT LAYER                              │

│         Streamlit Dashboard  │  REST API Consumers          │

└──────────────────┬───────────────────────┬──────────────────┘

│ HTTP                  │ HTTP

┌──────────────────▼───────────────────────▼──────────────────┐

│                    API LAYER (FastAPI)                        │

│   POST /analyze   GET /analyze/{id}   GET /listings/{dist}  │

│                   GET /health         GET /docs              │

└──────────────────┬──────────────────────────────────────────┘

│ Celery task queue

┌──────────────────▼──────────────────────────────────────────┐

│                  ASYNC WORKER LAYER (Celery + Redis)         │

│              run_analysis_pipeline task                      │

│              asyncio.run() → async orchestrator             │

└──────────────────┬──────────────────────────────────────────┘

│ LangGraph astream()

┌──────────────────▼──────────────────────────────────────────┐

│              AGENT ORCHESTRATION LAYER (LangGraph)           │

│                                                              │

│   AgentState (Pydantic BaseModel — shared memory bus)       │

│      │                                                       │

│   ┌──▼──────────┐  ┌──────────────┐  ┌──────────────────┐  │

│   │  Sourcing   │  │   Cleaning   │  │    Analyst       │  │

│   │   Agent     │→ │    Agent     │→ │    Agent         │  │

│   │             │  │              │  │                  │  │

│   │ Brave Search│  │ normalizer.py│  │ quant_tools.py   │  │

│   │ MCP Server  │  │ + LiteLLM   │  │ + LiteLLM        │  │

│   └─────────────┘  └──────────────┘  └──────────────────┘  │

│                                              │               │

│                                      ┌───────▼──────────┐   │

│                                      │   Risk Agent     │   │

│                                      │                  │   │

│                                      │compliance_tools  │   │

│                                      │.py + LiteLLM    │   │

│                                      └───────┬──────────┘   │

│                                              │               │

│                                      ┌───────▼──────────┐   │

│                                      │  Report Node     │   │

│                                      │  (assembles      │   │

│                                      │  final report)   │   │

│                                      └──────────────────┘   │

└──────────────────────────────────────────────────────────────┘

│

┌──────────────────▼──────────────────────────────────────────┐

│                    TOOL LAYER (MCP Servers)                   │

│                                                              │

│   PostgreSQL MCP Server          Brave Search MCP Server    │

│   ├── create_analysis_run        ├── search_real_estate     │

│   ├── insert_raw_listings        └── search_market_news     │

│   ├── insert_cleaned_listings                               │

│   ├── get_price_benchmarks                                  │

│   ├── insert_compliance_flags                               │

│   └── load_mock_data                                        │

└──────────────────────────────────────────────────────────────┘

│

┌──────────────────▼──────────────────────────────────────────┐

│                    DATA LAYER                                 │

│                                                              │

│   PostgreSQL 16 + TimescaleDB                               │

│   ├── raw_listings          (sourcing output)               │

│   ├── cleaned_listings      (normalization output)          │

│   ├── compliance_flags      (risk agent output)             │

│   ├── analysis_runs         (pipeline metadata)             │

│   └── price_history         (TimescaleDB hypertable)        │

│                             (time-series price tracking)    │

│                                                              │

│   Redis 7                                                   │

│   └── Celery broker + result backend                        │

└──────────────────────────────────────────────────────────────┘

### Data Flow: Request Lifecycle

Client posts POST /analyze with district list

│
FastAPI generates run_id, queues Celery task → returns 202

│
Celery worker picks up task, calls asyncio.run()

│
Async orchestrator: initialize_pool() → build_graph()

│
LangGraph streams through 4 agent nodes

│
Each node returns partial AgentState update

│
Final state assembled → investment_report generated

│
Report persisted to PostgreSQL analysis_runs table

│
Client polls GET /analyze/{run_id} → receives report

---

## 🤖 Agent Topology
┌─────────────────┐
                │   START NODE    │
                │  (initializes   │
                │   AgentState)   │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │ SOURCING AGENT  │──── error ──► ERROR NODE
                │                 │
                │ Tools:          │
                │ search_real_    │
                │ estate (MCP)    │
                └────────┬────────┘
                         │ raw_listings []
                         ▼
                ┌─────────────────┐
                │ CLEANING AGENT  │──── error ──► ERROR NODE
                │                 │
                │ Pass 1:         │
                │ normalizer.py   │
                │ (deterministic) │
                │                 │
                │ Pass 2:         │
                │ LiteLLM         │
                │ (semantic)      │
                └────────┬────────┘
                         │ cleaned_listings []
                         ▼
                ┌─────────────────┐
                │ ANALYST AGENT   │──── error ──► ERROR NODE
                │                 │
                │ quant_tools.py  │
                │ (median bench-  │
                │  mark, discount,│
                │  undervalued)   │
                │ no LLM picks    │
                └────────┬────────┘
                         │ benchmarks, undervalued_ids
                         ▼
                ┌─────────────────┐
                │  RISK AGENT     │──── error ──► ERROR NODE
                │                 │
                │ compliance_     │
                │ tools.py:       │
                │ ├─ Waqf flag    │
                │ ├─ Outlier/dup. │
                │ ├─ Zone note    │
                │ └─ VAT check    │
                └────────┬────────┘
                         │ compliance_flags []
                         ▼
                ┌─────────────────┐
                │  REPORT NODE    │
                │                 │
                │  Assembles:     │
                │  ├─ benchmarks  │
                │  ├─ undervalued │
                │  └─ compliance  │
                └────────┬────────┘
                         │ investment_report (str)
                         ▼
                       END

### Agent Responsibility Matrix

| Agent | LLM Role | Deterministic Role |
|-------|----------|-------------------|
| Sourcing | Query formulation, result structuring | Mock data filtering by district |
| Cleaning | Arabic→English translation, type inference | Price parsing, area conversion, plausibility drops |
| Analyst | fact-checked commentary from computed numbers (no picks) | median benchmark, discount and undervalued picks in `quant_tools.py` |
| Risk | none (0 LLM calls) | `compliance_tools.py` rule evaluation, verdict |

**Core Design Rule:**
> If a task relies on a fixed mathematical constant, defined syntactic
> pattern, or exact lookup — it is deterministic Python.
> If it requires semantic comprehension or multilingual reasoning
> — it is routed to the LLM.

---

## 🛠️ Tech Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| **Orchestration** | LangGraph 1.x (Subgraph pattern) | Deterministic state-machine control, audit trails, conditional routing |
| **LLM Abstraction** | LiteLLM | Provider-agnostic — swap Groq/Gemini/Ollama via single `.env` line |
| **Primary LLM** | Groq / llama-3.1-70b-versatile | Free tier, GPT-4 class reasoning, 6K tokens/min |
| **Backup LLM** | Gemini 1.5 Flash | 1M tokens/day free, zero-cost fallback |
| **State Schema** | Pydantic v2 BaseModel | Checkpoint serialization safety (vs TypedDict runtime erasure) |
| **Database** | PostgreSQL 16 + TimescaleDB | Time-series price depreciation modeling via hypertables |
| **MCP Servers** | Custom Python MCP SDK servers | Auditable tool layer between agents and infrastructure |
| **Evaluation** | Ragas + LangSmith | Generation faithfulness + answer relevance scoring |
| **API** | FastAPI 0.111+ | Async-first, lifespan context manager, OpenAPI auto-docs |
| **Task Queue** | Celery 5 + Redis 7 | Long-running pipeline runs (1-3 min) need separate worker process |
| **Monitoring** | Flower + LangSmith | Celery task telemetry + agent trace observability |
| **Dashboard** | Streamlit | Python-native MVP — communicates via HTTP only |
| **Dependencies** | Poetry 2.x (PEP 621) | Lockfile determinism, in-project `.venv`, Docker-compatible |
| **Containers** | Docker Compose | Single-command local stack (DB + Redis + API + Worker + Flower) |
| **Deployment** | Render.com | Free managed PostgreSQL + Redis + Docker services, no credit card |

### Zero-Cost Provider Map

| Service | Provider | Free Limit |
|---------|----------|-----------|
| LLM Inference | Groq | 6,000 tokens/min |
| LLM Backup | Google Gemini Flash | 1M tokens/day |
| Observability | LangSmith | 5,000 traces/month |
| Web Search | Brave Search API | 2,000 queries/month |
| Database (cloud) | Render.com PostgreSQL | 1GB free forever |
| Redis (cloud) | Render.com Redis | Free tier |
| Deployment | Render.com | Free web + worker services |

---

## 📁 Project Structure

KSA-Real-Estate-Agent/

│

├── .claude/

│   └── CLAUDE.md                    # Execution Layer contract for Claude Code

│

├── src/

│   ├── core/                        # Shared infrastructure — imported by all agents

│   │   ├── config.py                # Pydantic Settings v2 — single env var source of truth

│   │   ├── exceptions.py            # Custom exception hierarchy (KSAAgentError tree)

│   │   ├── logging_setup.py         # Structured JSON logging (JSONFormatter)

│   │   ├── state.py                 # LangGraph AgentState + RawListing + CleanedListing

│   │   └── database.py              # asyncpg connection pool singleton

│   │

│   ├── agents/

│   │   ├── sourcing/

│   │   │   ├── agent.py             # sourcing_node() — LangGraph node function

│   │   │   └── prompts.py           # SOURCING_SYSTEM_PROMPT + build_sourcing_prompt()

│   │   ├── cleaning/

│   │   │   ├── agent.py             # cleaning_node() — two-pass hybrid approach

│   │   │   ├── prompts.py           # Semantic-only prompt (translation, inference)

│   │   │   └── normalizer.py        # Deterministic parsing (price, area, district)

│   │   ├── analyst/

│   │   │   ├── agent.py             # analyst_node() — deterministic valuation

│   │   │   └── prompts.py           # optional commentary prompt

│   │   └── risk/

│   │       ├── agent.py             # risk_node() — compliance flag generation

│   │       └── prompts.py           # RISK_SYSTEM_PROMPT with Saudi regulatory rules

│   │

│   ├── tools/

│   │   ├── quant_tools.py           # Stats: z-score, district benchmarks, opportunity rank

│   │   └── compliance_tools.py      # Rules: Waqf, outliers, duplicates, VAT

│   │

│   ├── mcp_servers/

│   │   ├── postgres_server/

│   │   │   ├── schemas.py           # SQL DDL: 5 tables + TimescaleDB hypertable

│   │   │   ├── repository.py        # ListingRepository — Repository Pattern

│   │   │   └── server.py            # MCP server: 8 tools exposed to agents

│   │   └── search_server/

│   │       └── server.py            # Brave Search MCP: 2 tools, auto Riyadh context

│   │

│   ├── graph/

│   │   ├── builder.py               # build_graph() — full LangGraph assembly

│   │   ├── router.py                # Conditional edge routing functions

│   │   └── checkpointer.py          # MemorySaver (dev) / AsyncPostgresSaver (prod)

│   │

│   ├── api/

│   │   ├── main.py                  # FastAPI app — lifespan, CORS, router registration

│   │   ├── dependencies.py          # Depends() providers (analytics repository)

│   │   ├── schemas/

│   │   │   ├── __init__.py          # Request/response Pydantic v2 models

│   │   │   └── analytics.py         # Analytics response models

│   │   └── routes/

│   │       ├── analysis.py          # POST /analyze, GET /analyze/{run_id}

│   │       ├── analytics.py         # GET /api/v1/analytics/* (React dashboard)

│   │       └── listings.py          # GET /listings/{district}

│   │

│   ├── workers/

│   │   ├── celery_app.py            # Celery app factory + configuration

│   │   └── tasks.py                 # run_analysis_pipeline — asyncio.run() pattern

│   │

│   └── dashboard/

│       └── app.py                   # Streamlit MVP — 4 tabs, HTTP-only API client

│

├── evals/

│   ├── datasets/

│   │   ├── cleaning_eval_dataset.json   # 15 golden records (translation, normalization)

│   │   ├── analyst_eval_dataset.json    # 10 golden records (benchmarks, undervalue)

│   │   └── risk_eval_dataset.json       # 10 golden records (compliance flags)

│   ├── judges/

│   │   ├── faithfulness.py          # FaithfulnessJudge — Ragas faithfulness metric

│   │   └── relevance.py             # AnswerRelevanceJudge — Ragas relevance + fastembed

│   └── runner.py                    # CI/CD eval orchestrator — exits 1 on FAIL

│

├── data/

│   ├── mock/

│   │   └── riyadh_listings.json     # 50 realistic listings, 8 districts, injected issues

│   └── migrations/

│       └── runner.py                # Standalone schema migration (no Alembic)

│

├── tests/

│   ├── conftest.py                  # Shared fixtures: sample listings, agent state

│   ├── unit/

│   │   ├── test_exceptions.py       # Exception hierarchy + context tests

│   │   ├── test_state.py            # AgentState, RawListing, CleanedListing tests

│   │   ├── test_logging.py          # JSONFormatter, setup_logging, get_logger tests

│   │   ├── test_database.py         # Pool singleton + repository (mocked asyncpg)

│   │   ├── test_normalizer.py       # 21 deterministic parsing tests

│   │   ├── test_quant_tools.py      # 7 statistical analysis tests

│   │   ├── test_compliance_tools.py # 8 compliance rule tests

│   │   ├── test_evals.py            # 7 eval infrastructure tests (mocked Ragas)

│   │   └── test_api.py              # 8 FastAPI endpoint tests (TestClient)

│   └── integration/

│       ├── test_mcp_servers.py      # MCP tool registration + handler tests

│       └── test_graph.py            # Graph compilation + routing tests

│

├── docs/

│   └── architecture.md              # Architecture documentation (progressive)

│

├── Dockerfile                       # python:3.10-slim, Poetry, non-root user

├── docker-compose.yml               # db + redis + flower + api + worker

├── render.yaml                      # Render.com deployment manifest

├── pyproject.toml                   # PEP 621 compliant, Poetry 2.x

├── .env.example                     # All env vars with signup links

├── .gitignore                       # .venv, .env, pycache, logs

└── README.md                        # This file

---

## 🚀 Quick Start

### Prerequisites

- Python 3.10.10
- Docker Desktop (for PostgreSQL + Redis + TimescaleDB)
- Poetry 2.x (`pip install poetry`)

### 1. Clone and Install

```bash
git clone https://github.com/yourusername/KSA-Real-Estate-Agent.git
cd KSA-Real-Estate-Agent

# Configure Poetry to create .venv inside project
poetry config virtualenvs.in-project true

# Install all dependencies
poetry install

# Activate virtual environment
# Windows:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate
```

### 2. Configure Environment

```bash
# Copy the example env file
cp .env.example .env

# Edit .env and add your API keys:
# Required:
#   GROQ_API_KEY      → console.groq.com (free, no credit card)
#   LANGSMITH_API_KEY → smith.langchain.com (free dev tier)
#   BRAVE_SEARCH_API_KEY → brave.com/search/api (2K/month free)
```

### 3. Start Infrastructure

```bash
# Start PostgreSQL (TimescaleDB) + Redis + Flower monitoring
docker-compose up db redis flower -d

# Verify services are healthy
docker-compose ps
```

### 4. Run Database Migrations

```bash
python data/migrations/runner.py
# Expected: Migration completed successfully
```

### 5. Load Mock Data

```bash
python -c "
import asyncio
from src.core.database import initialize_pool, close_pool
from src.mcp_servers.postgres_server.repository import ListingRepository

async def load():
    await initialize_pool()
    repo = ListingRepository()
    result = await repo.load_mock_data('data/mock/riyadh_listings.json', 'seed-run-001')
    print(f'Loaded: {result}')
    await close_pool()

asyncio.run(load())
"
```

### 6. Start API Server

```bash
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000

# Verify:
# API docs:    http://localhost:8000/docs
# Health:      http://localhost:8000/health
```

### 7. Start Celery Worker (new terminal)

```bash
celery -A src.workers.celery_app.celery_app worker \
  --loglevel=info --concurrency=2
```

### 8. Start Streamlit Dashboard (new terminal)

```bash
streamlit run src/dashboard/app.py
# Opens: http://localhost:8501
```

### 9. Run Full Docker Stack (Alternative)

```bash
# Start everything at once
docker-compose up --build

# Services:
# FastAPI:    http://localhost:8000/docs
# Streamlit:  http://localhost:8501
# Flower:     http://localhost:5555
# PostgreSQL: localhost:5432
# Redis:      localhost:6379
```

---

## 📡 API Reference

### POST /analyze

Submit a new analysis pipeline run. Returns immediately with `run_id`.

```bash
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "districts": ["Olaya", "KAFD", "Al_Malqa"],
    "max_listings_per_district": 10,
    "use_mock_data": true
  }'
```

```json
{
  "run_id": "a3f8c2d1-...",
  "status": "queued",
  "status_url": "/analyze/a3f8c2d1-...",
  "message": "Analysis pipeline queued successfully"
}
```

### GET /analyze/{run_id}

Poll for pipeline status and retrieve completed report.

```bash
curl http://localhost:8000/analyze/a3f8c2d1-...
```

```json
{
  "run_id": "a3f8c2d1-...",
  "status": "complete",
  "current_phase": "complete",
  "investment_report": "═══ RIYADH REAL ESTATE INVESTMENT INTELLIGENCE REPORT ═══\n...",
  "error": null
}
```

**Status values:** `queued` → `running` → `complete` | `failed`

### GET /listings/{district}

Retrieve normalized listings for a specific district.

```bash
curl "http://localhost:8000/listings/Olaya?limit=20"
```

```json
{
  "district": "Olaya",
  "total": 8,
  "avg_price_per_sqm": 13250.0,
  "listings": [...]
}
```

**Valid districts:** `Olaya`, `Al_Malqa`, `Al_Nakheel`, `Al_Rawdah`,
`KAFD`, `Al_Naseem`, `Al_Shifa`, `Al_Wurud`

### GET /health

```json
{
  "status": "healthy",
  "database": "healthy",
  "redis": "healthy",
  "version": "0.1.0"
}
```

### Analytics API — `/api/v1/analytics` (Phase 6A)

Read-only aggregations for the React dashboard. All aggregation runs in
SQL (`AnalyticsRepository`) over the **latest snapshot of each listing**.

Every endpoint takes **`data_mode=live|demo|all`** (default `live`). Live =
rows from live runs only; Demo = mock runs, legacy rows from before 6E.1 and
seeded price history; medians and discounts are computed within the chosen
mode, so demo data never skews live benchmarks.
A listing is **undervalued** when its price/m² is ≥ 20% below its
district median. Errors: `422` invalid params, `400` bucket wider than
window, `503` database unavailable.

| Endpoint | Query params | Returns |
|----------|--------------|---------|
| `GET /kpis` | — | total listings, districts covered, median SAR/m², undervalued count, high/critical flag count, last run time |
| `GET /heatmap` | — | `{district, property_type, median_price_per_sqm, listing_count}` cells |
| `GET /price-history` | `district`, `days` (1–365, default 90), `bucket` (`1h`/`6h`/`1d`/`7d`), `group_by=district` | TimescaleDB `time_bucket` median SAR/m² series; with `group_by`, one series per district in a single query |
| `GET /listings` | `district`, `property_type`, `undervalued_only`, `min_discount_pct`, `limit` (≤200), `offset` | Paginated listings with `discount_vs_district_median_pct` + compliance flags, sorted by discount desc |
| `GET /districts` | — | Districts with listing counts (for dropdowns) |
| `GET /listings/{listing_id}` | — | Full listing detail: `normalized_at`, compliance flags with `id` / `flagged_at`; `404` if unknown |
| `GET /meta` | — | Districts and property types with listing counts (filter dropdowns) |

```bash
curl "http://localhost:8000/api/v1/analytics/listings?district=Olaya&undervalued_only=true&limit=20"
```

Browser origins are controlled by `CORS_ORIGINS` (comma-separated,
default `http://localhost:5173`). For dev charts, seed 90 days of
synthetic history (development only, idempotent):

```bash
python -m scripts.seed_price_history --days 90
```

---

### Pipeline runs API — `/api/v1/runs` (Phase 6E)

Start pipeline runs and follow agent progress live. The Celery task writes a
`run_events` row when each graph node starts and finishes (plus a terminal
`run` event); the API streams them over Server-Sent Events.

| Endpoint | Notes |
|----------|-------|
| `GET /config` | Form caps (`RUN_MAX_DISTRICTS`, `RUN_MAX_LISTINGS_PER_DISTRICT`) |
| `POST /` | Body `{districts[], max_listings_per_district, use_mock_data?}` → `202 {run_id, stream_url, events_url}` |
| `GET /` | Latest runs (`limit` ≤ 50, default 20) with status and duration |
| `GET /{run_id}` | Status, timings, full report once finished; `404` if unknown |
| `GET /{run_id}/events?after_seq=0` | JSON events after a sequence number (polling fallback) |
| `GET /{run_id}/stream` | SSE: `run_event` (id = seq), `: heartbeat` every 15 s, `end` when finished; honours `Last-Event-ID` |

```bash
RUN=$(curl -s -X POST http://localhost:8000/api/v1/runs -H "Content-Type: application/json"   -d '{"districts":["Olaya","KAFD"],"max_listings_per_district":10}' | jq -r .run_id)
curl -N http://localhost:8000/api/v1/runs/$RUN/stream
```

> **Data mode is per run** (Phase 6E.1): `use_mock_data: true` (default) =
> Demo, sourcing from the mock dataset; `false` = Live, Brave Search
> (`BRAVE_SEARCH_API_KEY` required, else `400`). Cleaning, analysis and risk
> call the LLM in both modes. The mode is stored on `analysis_runs.use_mock_data`
> and every persisted row (`is_mock`).
>
> **Districts and the cap are honoured** (Phase 6E.2): sourcing only queries the
> requested districts (canonicalised, unknown names → `400`) and keeps at most
> `max_listings_per_district` per district. Cleaning drops listings with a reason —
> `non_listing_url`, `missing_price`, `missing_area`, `unknown_district`,
> `out_of_scope`, `failed_validation` — and records a `data_funnel`
> (found → valid → dropped by reason), returned by `GET /runs/{id}`. A run with
> 0 valid listings ends as **`completed_no_data`** and skips the Analyst, Risk
> and Report LLM calls.
>
> **Sourcing reports what it did and fails loudly** (Phases 6E.3a/b): the
> `sourcing_agent` event payload carries `sourcing` — every query (with results,
> single-listing URLs and kept listings), the query budget, per-portal yield
> (results → single listings → with price / area / both → kept), drop reasons,
> and search errors (count + first message). If every search fails, sourcing
> **fails** with that reason; searches that return nothing usable end the run as
> `completed_no_data` with a plain reason ("search returned 0 results", or which
> drops removed everything). The Run page shows this report under the funnel.
>
> **Worker logs**: the Celery worker uses the app's JSON logging (it handles
> Celery's `setup_logging` signal), so agent logs — and `Celery task started` /
> `Celery task finished` with `run_id` — appear in the worker terminal.
> `extra={...}` fields such as `run_id` are included in every JSON log line.

---

## 🔎 Data sources

Live runs use **public search-result snippets only**, via the Brave Search API.
**No listing page is ever fetched.**

- **Queries**: per district, `site:` queries for Bayut (`bayut.sa`), Property
  Finder (`propertyfinder.sa`), Aqar (`sa.aqar.fm`) and Wasalt (`wasalt.sa`),
  for apartments and villas, using the district's display name. Sent in order
  of expected yield until the district has `cap` usable listings or its
  **query budget** is spent (`MAX_SEARCH_QUERIES_PER_DISTRICT`, default 8 —
  so a run sends at most 8 × districts queries).
- **Single listings only**: a per-portal URL classifier
  (`src/agents/sourcing/portals.py`) keeps listing pages and rejects index,
  pagination and filter pages. Cleaning uses the same classifier.
- **Deterministic extraction** (`src/agents/sourcing/extraction.py`, no LLM):
  price (SAR) and area (m²) from the title and snippet. Bayut: price from the
  title, area from the snippet. Aqar: title only (its snippets mix in other
  listings). Areas given only in sqft are not trusted (`sqft_suspect`). Each
  raw listing records where its price and area came from (`price_source`,
  `area_source`: `title` / `snippet`) and its `portal`.
- **Listings are deduplicated** by portal + listing id and built in code;
  sourcing makes **0 LLM calls**.
- Snippets are the search engine's copy of a page and can be stale or
  incomplete; expect roughly half of the single-listing results to carry both
  a price and an area. Respect each portal's terms of use.

### Data sanity and risk calibration (Phase 6E.3c)

- **Hard plausibility rules** (cleaning, deterministic, before any LLM call):
  listings outside `MIN_AREA_SQM`–`MAX_AREA_SQM` (default 20–50,000 m²) or
  `MIN_PRICE_PER_SQM`–`MAX_PRICE_PER_SQM` (default 500–60,000 SAR/m²) are
  dropped as `implausible_area` / `implausible_price_per_sqm` (bounds
  inclusive). Defaults come from the real data: valid listings span
  ~80–900 m² and ~2,600–31,000 SAR/m²; a yearly rent read as a sale price
  (e.g. SAR 33/m²) falls far below the floor.
- **Outlier flag, not a drop**: when a district has at least
  `OUTLIER_MIN_DISTRICT_LISTINGS` (default 5) valid listings in a run, each
  listing's price/m² is compared with the district median using a robust
  z-score (median/MAD; `OUTLIER_ROBUST_Z`, default 3.5). Flagged listings are
  never counted as undervalued opportunities; the Risk agent lists them as
  "suspect — verify" with the reason, and the Explorer shows a badge.
- **Risk calibration**: only real signals become flags (Waqf = critical;
  price outlier and duplicate listing = medium "suspect — verify"; VAT = info).
  See Phase 6E.3d for licences and ownership zones.
- **Reports** use short listing ids (`BAYUT-88100288`) with the URL on its own
  line, never print districts without a usable benchmark, and state the data
  source (portal, price/area from title or snippet).
- **Legacy cleanup**: `poetry run python -m scripts.mark_legacy_live_rows`
  lists live rows from before portal-based sourcing (dry run); `--apply` marks
  them demo (`is_mock = true`); `--delete --apply` instead deletes them from
  `cleaned_listings` and `price_history` in one transaction (raw listings are
  kept). Both refuse `APP_ENV=production`.

### Compliance accuracy (Phase 6E.3d)

- **No RERA check.** RERA is Dubai's regulator; Riyadh listings fall under
  REGA. Search snippets don't show advertisement licence numbers, so there is
  no per-listing licence flag. The report's DATA SOURCE section carries one
  note: verify each listing with REGA's advertisement licence inquiry before
  acting. A number shown after "license"/"ترخيص" is stored as text
  (`ad_licence_number`) and never verified.
- **Non-Saudi ownership.** The law has been in force since January 2026, and
  ownership is allowed only inside REGA-designated zones. The report gives a
  neutral note, with each district's status from `src/core/ownership_zones.py`
  (default `unverified`; the code never claims a district is in or out of a
  zone). The Explorer drawer shows "Zone: verify" and the table has no badge.
- **Verdict wording** fits snippet data: "No automated red flags — verify
  each listing on the source page" (or the suspect/critical variants). The
  risk agent is deterministic (0 LLM calls).
- **Market analysis is built in code** from the benchmarks: display names
  ("Al Malqa"), only districts with a benchmark, one sentence for the rest.
  No LLM-written district claims.
- **Riyadh context required for district matches.** A result must mention
  Riyadh (الرياض) in its title, snippet or URL; Bayut districts come from the
  title's "in <district>, <area>" only. "Al Nakhil, Rumah" is dropped as
  `not_riyadh` instead of matching Al Nakheel.
- Old `missing_rera`, `rera_unverified` and `foreign_ownership_restricted`
  rows in the database are filtered out of analytics, not deleted.

### Deterministic valuation (Phase 6E.3e)

- **One benchmark everywhere.** `quant_tools.district_benchmarks` is the
  district benchmark: the **median** price/m² of the district's valid,
  non-outlier listings (the latest snapshot of each, one data mode). The
  analyst, the report, the analytics API (dashboard) and the MCP
  `get_price_benchmarks` tool all use it, so their numbers match. The
  analyst merges this run's listings into the stored ones, which is exactly
  what the dashboard shows once the run is saved.
- A district needs at least `OUTLIER_MIN_DISTRICT_LISTINGS` (default 5)
  non-outlier listings for a benchmark; without one, the dashboard shows
  "No benchmark" and the listing is never undervalued.
- **"Undervalued" is decided in code**: discount vs the benchmark ≥
  `UNDERVALUED_DISCOUNT` (default 20%), a benchmark exists, and the listing
  is not a flagged outlier. Listed largest discount first.
- The LLM selects nothing. With `ANALYST_COMMENTARY=true` (default) it
  writes a short commentary from aggregate facts only (benchmarks, counts,
  threshold; no listing ids). Code fact-checks it: every number must be in
  the facts, no listing may be named, and only districts with a benchmark may
  be named. Otherwise it is dropped. It is shown only in the report's own
  labeled **ANALYST COMMENTARY** section. **2 LLM calls per run** (cleaning 1,
  commentary 1); `ANALYST_COMMENTARY=false` makes it 1.
- The report says "median of N live listings, outliers excluded" for each
  benchmark and shows each opportunity's discount. Same input → same report
  (apart from the commentary text).
- `/api/v1/analytics/meta` returns `undervalued_threshold_pct`, so the
  Explorer's "Undervalued only" hint and the Overview empty state follow
  `UNDERVALUED_DISCOUNT`. The heatmap is a different view: medians per
  district and property type over all valid listings, outliers included.
- **One-off cleanup**: `poetry run python -m scripts.remove_misplaced_live_listings`
  lists the live rows of BAYUT-88102409 (Al Yasmin, stored as Olaya) and
  BAYUT-88053218 (Rumah, stored as Al Nakheel). This is a dry run. `--apply` deletes their
  `cleaned_listings` and `price_history` rows in one transaction (raw
  listings are kept). It refuses `APP_ENV=production`.

---

## 📊 Evaluation Suite

The Ragas evaluation suite provides quantitative quality assurance
across three agent categories:

```bash
# Run full evaluation suite (requires GROQ_API_KEY in .env)
python -m evals.runner
```
═══════════════════════════════════════════

RAGAS EVALUATION SUITE

═══════════════════════════════════════════

Overall Status: PASS
Metric Results:

cleaning_faithfulness:  0.89  [PASS ≥0.75]

analyst_faithfulness:   0.84  [PASS ≥0.75]

analyst_relevance:      0.91  [PASS ≥0.75]

risk_faithfulness:      0.87  [PASS ≥0.75]

═══════════════════════════════════════════



## 🗺️ Roadmap

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Scaffolding: Poetry, Docker Compose, CLAUDE.md | ✅ |
| Phase 1 | Core layer: config, exceptions, logging, state | ✅ |
| Phase 2 | Data layer: asyncpg, TimescaleDB, MCP servers | ✅ |
| Phase 3 | Agent topology: LangGraph, 4 agents, tools | ✅ |
| Phase 4 | Ragas evaluation suite, golden datasets, CI runner | ✅ |
| Phase 5 | FastAPI, Celery, Streamlit, Docker, Render.com | ✅ |
| Phase 6 | E2E smoke test, live deployment, portfolio packaging | 🚧 |
| Phase 6A | Analytics API (`/api/v1/analytics`) for React dashboard | ✅ |
| Phase 6B–D | React dashboard (`frontend/`): Overview, Market Explorer, Price Trends | ✅ |
| Phase 6E | Run Pipeline page: live agent timeline over SSE (`/api/v1/runs`) | ✅ |
| Phase 6E.1 | Optional provider keys + startup validation; per-run Demo/Live; `data_mode` analytics | ✅ |
| Phase 6E.2 | Runs honour districts/cap; canonical districts; data funnel; `completed_no_data` | ✅ |
| Phase 6E.3a | Worker logs visible; sourcing report per run; fail-loud sourcing; display-name queries | ✅ |
| Phase 6E.3b | Real single listings from search snippets: portal URL classifier, deterministic price/area extraction, over-fetch with query budget, 0 LLM calls in sourcing | ✅ |
| Phase 6E.3c | Data sanity: plausibility drops, robust outlier flags, calibrated risk, report fixes, per-step durations | ✅ |
| Phase 6E.3d | Compliance accuracy: REGA licence note (no RERA), neutral ownership-zone note, snippet-appropriate verdict, deterministic market summary, Riyadh-context district matching | ✅ |
| Phase 6E.3e | Deterministic valuation: one shared median benchmark (analyst, report, API), undervalued decided in code, fact-checked LLM commentary section, threshold via /meta, misplaced-listing cleanup | ✅ |
| Phase 7 | Next.js dashboard upgrade, advanced analytics | 📋 |
| Phase 8 | Live data integration (Aqar.sa, Bayut.sa) | 📋 |

NOTE: Currently, on phase 5, will move to phase 6 for deployment and then Phase 7 and Phase 8 afterwards.

## 👨‍💻 Author

Built as a AI Engineering portfolio project targeting the
GCC technology market, demonstrating production-grade agentic AI
system design with enterprise coding standards by Aaish Faisal Hameedi.

---

*Built with LangGraph · LiteLLM · FastAPI · PostgreSQL + TimescaleDB · Ragas*
