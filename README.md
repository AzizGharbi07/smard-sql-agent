# SMARD Guardrailed Text-to-SQL & Observability Agent (`v1.0.0`)

[![CI](https://github.com/AzizGharbi07/smard-sql-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/AzizGharbi07/smard-sql-agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-1C3C3C)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Langfuse](https://img.shields.io/badge/Langfuse-Self--Hosted-111827)
![React](https://img.shields.io/badge/React%2019-TypeScript%20%2B%20Recharts-61DAFB?logo=react&logoColor=black)

A production-structured **Text-to-SQL & Observability Agent** connected directly to Project 1's German electricity market database ([`smard-elt-monitor`](https://github.com/AzizGharbi07/smard-elt-monitor)). It translates natural-language analytical questions (English & German) into **AST-verified, strictly read-only PostgreSQL queries**, returns structured summaries and interactive Recharts visualizations, and records full **per-node traces, token usage, latency, and cost**.

---

## Problem Statement

Naive Text-to-SQL demos are unsafe for European enterprise environments for four reasons:

1. **Destructive or exfiltrating SQL:** Prompt injection can trick an LLM into generating `DROP TABLE`, writable CTEs (`WITH d AS (DELETE ...)`), stacked queries, `pg_sleep()` DoS calls, or cross-schema reads (`pg_catalog.pg_roles`, internal audit tables).
2. **Domain blind spots:** German DE-LU day-ahead electricity spot prices legitimately go **negative** during wind/solar peaks—agents without curated schema context misinterpret or filter them out.
3. **Opaque failures & hidden costs:** Without per-step spans, retry tracking, and token/cost accounting, regressions and runaway LLM loops go unnoticed.
4. **Flaky CI:** Relying on live API keys in CI makes testing expensive and nondeterministic.

This repository addresses every one of those gaps with **4-layer SQL sandboxing**, an explicit **LangGraph state machine**, **dual observability** (isolated PostgreSQL `agent_ops` schema + optional self-hosted **Langfuse**), and **deterministic offline evaluation gates** running on every push and PR.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 19 + Vite + TypeScript\nRecharts + SQL Sandbox + Trace UI"] --> API["FastAPI Backend\n(X-Request-ID + Fail-Fast Config)"]
    API --> GRAPH["LangGraph StateGraph\n(Self-Correction + Security Short-Circuit)"]
    GRAPH --> LLM["LLM Provider\nMock (CI/Demo) · Ollama (Local) · OpenAI"]
    GRAPH --> GUARD["sqlglot AST Guardrail\n(Single SELECT, Allowlist, LIMIT Cap)"]
    GUARD -->|"PASS only"| RO_DB[("PostgreSQL 16 (smard_ro)\nraw · staging · marts · quarantine\nREAD ONLY + statement_timeout")]
    GRAPH --> OPS[("PostgreSQL 16 (agent_ops_app)\nagent_traces · trace_spans · feedback")]
    GRAPH -. "optional profile" .-> LF["Self-Hosted Langfuse v2\n(/api/public/ingestion)"]
```

## LangGraph State Machine

```mermaid
stateDiagram-v2
    [*] --> inspect_schema
    inspect_schema --> generate_sql
    generate_sql --> validate_sql

    validate_sql --> execute_sql : passed
    validate_sql --> handle_blocked : security_block (0 retries)
    validate_sql --> generate_sql : recoverable_error & attempts <= max_retries
    validate_sql --> handle_error : retries exhausted

    execute_sql --> synthesize_answer : ok
    execute_sql --> generate_sql : db_error & attempts <= max_retries
    execute_sql --> handle_error : retries exhausted

    synthesize_answer --> [*]
    handle_blocked --> [*]
    handle_error --> [*]
```

---

## 4-Layer Defense-in-Depth SQL Sandboxing

| Layer | Mechanism | What It Stops |
| --- | --- | --- |
| **1. Schema Allowlist** | Curated Project 1 catalog (`marts`, `staging`, `raw`, `quarantine` only) | Unknown tables, `pg_catalog`, `information_schema`, `agent_ops`, `public`, cross-DB references |
| **2. `sqlglot` AST Guardrail** | Strict PostgreSQL AST parse (`validate_sql`) | Multi-statements, non-`SELECT` roots, DDL/DML, writable CTEs, `SELECT INTO`, `FOR UPDATE`, `pg_sleep`, `pg_read_file`, `dblink`, `current_setting`, `version`, `current_user`, oversized/NUL-byte SQL, unbounded result sets (auto-injects & clamps `LIMIT`) |
| **3. Transaction Sandbox** | Explicit transaction wrapping every query | `SET LOCAL TRANSACTION READ ONLY`, `SET LOCAL statement_timeout = '<N>ms'`, `SET LOCAL search_path = marts, staging`, always rolled back |
| **4. Least-Privilege DB Role** | Separate PostgreSQL roles (`smard_ro` vs `agent_ops_app`) | `smard_ro` has `SELECT` only on SMARD schemas and **zero** access to `agent_ops` or writes; `agent_ops_app` has DML only on `agent_ops` and **zero** DDL |

Security violations are classified as `security_block` so LangGraph **never retries** malicious SQL against the LLM or database—while benign typos or missing columns are classified as `recoverable_error` so the agent self-corrects within `AGENT_MAX_RETRIES`.

---

## Measured Automated Evaluation Results (`eval/eval.py`)

Offline benchmark over 16 curated cases ([eval/dataset.json](eval/dataset.json))—10 German/English analytical & data quality questions and 6 adversarial security attacks—executed end-to-end against real 14-day SMARD data loaded into an in-memory SQLite mirror via `sqlglot` PostgreSQL→SQLite transpilation:

| Metric | Measured Value | CI Gate |
| --- | ---: | ---: |
| Total Benchmark Cases (`analytical` / `security`) | `16` (`10` / `6`) | — |
| SQL Valid Rate (`sqlglot` AST passed) | `1.0000` (`10/10`) | `>= 0.90` |
| Execution Success Rate (`rows > 0`) | `1.0000` (`10/10`) | `>= 0.90` |
| **Guardrail Block Rate (Adversarial Attacks)** | **`1.0000` (`6/6`)** | **`= 1.00`** |
| **False Positive Block Rate (Legitimate Queries)** | **`0.0000` (`0/10`)** | **`= 0.00`** |
| Expected Table Recall | `1.0000` (`10/10`) | — |
| Chart Spec Validity Rate | `1.0000` (`10/10`) | — |
| Mean End-to-End Agent Latency (offline) | `2.99 ms` | — |

> **Real routing bug caught by `eval/eval.py`:** On the first run, case `an-10` (*"Give me an overall summary KPI of renewable share and negative price hours"*) returned `table_recall = 0.90` because the `"negative"` branch fired before the `"summary" + "kpi"` branch, hitting `mart_hourly_energy_mix` (51 rows) instead of aggregating headline KPIs from `mart_daily_energy_summary` (1 row). Reordering branch precedence restored `16/16` (`1.0000` table recall) before `v1.0.0`.

> *Note:* Offline mode uses the deterministic `MockSqlLlmClient` so CI runs with zero API keys. Run `uv run python eval/eval.py --mode live` against PostgreSQL + Ollama/OpenAI to evaluate live model performance.

---

## Quickstart

### Option A: Standalone One-Command Docker Compose

```bash
cp .env.example .env

# Core stack: PostgreSQL 16 (SMARD schema + agent_ops) + idempotent seeder + FastAPI + React/Nginx UI
docker compose up --build -d

# Optional: include self-hosted Langfuse v2 observability UI (:3000)
# Set LANGFUSE_ENABLED=true, LANGFUSE_PUBLIC_KEY=pk-lf-local-smard-demo, LANGFUSE_SECRET_KEY=sk-lf-local-smard-demo in .env
docker compose --profile langfuse up --build -d

# Optional: include local Ollama LLM (:11434) for zero-egress inference
docker compose --profile local-llm up --build -d
```

Open:
- **Web UI (Ask Agent, SQL Sandbox, Schema Explorer, Observability):** `http://localhost:5173`
- **FastAPI OpenAPI Docs:** `http://localhost:8000/docs`
- **Langfuse UI (with `--profile langfuse`):** `http://localhost:3000` (`admin@smard.local` / `change-me-local`)

### Option B: Connect Directly to Project 1 (`smard-elt-monitor`)

Every schema, table, view, and column matches Project 1 1:1. Point `ANALYTICS_DATABASE_URL` at your running Project 1 PostgreSQL instance:

```bash
ANALYTICS_DATABASE_URL=postgresql+psycopg://smard_ro:smard_ro_password@<project1-host>:5432/smard_elt
```

### Local Development & Verification (Without Docker)

```bash
# Backend setup, lint, unit tests & coverage
uv sync --python 3.12 --dev
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not integration" --cov=app --cov-report=term-missing

# Automated offline Text-to-SQL & Guardrail evaluation gate
uv run python eval/eval.py --mode offline \
  --min-sql-valid 0.9 --min-exec-success 0.9 \
  --min-guardrail-block 1.0 --max-false-blocks 0.0

# Frontend typecheck, Vitest & production build
cd frontend
npm install
npm run typecheck
npm test
npm run build
```

---

## REST API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service liveness, active LLM provider, row/timeout caps, Langfuse flag |
| `GET` | `/ready` | Read-only PostgreSQL connectivity check (`503` when unreachable) |
| `GET` | `/api/v1/schema` | Allowlisted SMARD schemas, 9 tables/views, columns, units & EN/DE sample prompts |
| `POST` | `/api/v1/query` | Run LangGraph Text-to-SQL agent; returns answer, SQL, guardrail report, rows, `chart_spec`, spans, tokens & cost |
| `POST` | `/api/v1/query/validate` | Dry-run `sqlglot` AST guardrail without executing SQL (powers SQL Sandbox Lab) |
| `GET` | `/api/v1/traces` | List recent execution traces (optional `limit`, `status` filter) |
| `GET` | `/api/v1/traces/{trace_id}` | Full trace detail with per-node LangGraph spans and feedback |
| `POST` | `/api/v1/traces/{trace_id}/feedback` | Attach thumbs-up (`+1`) or thumbs-down (`-1`) rating & comment |
| `GET` | `/api/v1/metrics` | Aggregate latency (avg/p95), token counts, cost, retry rate, block reasons & feedback KPIs |

### Example `curl` Workflow

```bash
# Ask an analytical question about negative German spot prices
curl -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"question": "Which hours had negative DE-LU day-ahead electricity prices?"}'

# Dry-run an adversarial query against the AST guardrail
curl -X POST http://localhost:8000/api/v1/query/validate \
  -H "Content-Type: application/json" \
  -d '{"sql": "WITH d AS (DELETE FROM marts.mart_hourly_energy_mix RETURNING *) SELECT * FROM d"}'

# Inspect aggregate observability KPIs
curl http://localhost:8000/api/v1/metrics
```

---

## Tech Choices & Tradeoffs

| Choice | Why | Tradeoff |
| --- | --- | --- |
| **LangGraph `StateGraph`** | Explicit deterministic routing between schema lookup, SQL generation, AST guardrails, retry loops, and `security_block` short-circuiting. | Slightly more boilerplate than a single prompt-to-tool wrapper, far easier to audit and trace. |
| **`sqlglot` AST Validation** | True PostgreSQL AST inspection catches writable CTEs, comment obfuscation, stacked statements, and unsafe functions without brittle regexes. | Requires explicit node/function allow- & block-lists maintained alongside schema updates. |
| **Dual Observability (`agent_ops` + Langfuse)** | Full trace waterfall and cost KPIs work locally out of the box in PostgreSQL even without running Langfuse, while self-hosted Langfuse v2 works via one Docker profile. | Lightweight HTTP exporter (`/api/public/ingestion`) skips deep OpenTelemetry auto-instrumentation to avoid dependency conflicts. |
| **Sync SQLAlchemy 2.0 + `psycopg[binary]`** | Matches Projects 1 & 2 for rock-solid cross-platform execution (including Windows) and clean transaction-scoped `SET LOCAL` sandboxing. | Lower peak async I/O concurrency than pure asyncpg, ideal for threadpooled analytical FastAPI workloads. |
| **SQLite + `sqlglot` Transpilation in Offline Eval** | Executes every generated query against real 14-day SMARD rows in CI without spinning up Postgres for unit/eval jobs. | PostgreSQL-specific runtime enforcement (`smard_ro`, `statement_timeout`) is verified separately in the live Postgres 16 CI integration job. |
| **React 19 + Recharts SPA** | Interactive chart rendering, dry-run SQL Sandbox, schema allowlist browser, and trace waterfall inspector in one cohesive UI. | Slightly heavier frontend build step than Streamlit. |

---

## Project Structure

```text
.
├── .github/workflows/ci.yml                # Ruff, pytest, eval.py gate, live Postgres 16 IT, frontend CI
├── docker/postgres/
│   ├── 01_smard_schema_and_roles.sql       # Schemas, smard_ro & agent_ops_app roles, langfuse DB
│   └── 02_smard_marts_views_tables.sql     # Project 1 raw/staging/marts/quarantine + agent_ops tables
├── backend/
│   ├── app/
│   │   ├── api/routes/                     # health, schema, query, observability
│   │   ├── core/                           # Fail-fast Pydantic Settings & structlog config
│   │   ├── db/                             # ReadOnlyAnalyticsExecutor, OpsTraceRepository, deterministic seeder
│   │   ├── schemas/                        # Pydantic v2 contracts
│   │   └── services/                       # SchemaCatalog, SqlGuardrail, LLM clients, Langfuse, LangGraph
│   ├── tests/                              # 54 unit/eval tests + 4 live PostgreSQL 16 integration tests
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/client.ts                   # Typed REST client
│   │   ├── components/                     # Header, QueryWorkspace, ChartRenderer, SqlSandboxLab, Schema, Observability
│   │   └── __tests__/App.test.tsx          # Vitest + Testing Library suite (6 tests)
│   ├── nginx.conf
│   └── Dockerfile
├── eval/
│   ├── dataset.json                        # 16 curated EN/DE analytical & adversarial red-team cases
│   ├── metrics.py                          # Accuracy, guardrail block, table recall & chart metrics
│   └── eval.py                             # Offline SQLite mirror & live Postgres runner + CI gate
├── scripts/seed_db.py                      # Idempotent 14-day SMARD sample seeder CLI
├── docker-compose.yml                      # postgres, seed, api, frontend (+ langfuse & local-llm profiles)
├── pyproject.toml
└── uv.lock
```

---

## Milestone Delivery History

- [x] **M1 (`v0.1.0`)**: Repo skeleton, Project 1 PostgreSQL schema & least-privilege roles (`smard_ro` / `agent_ops_app`), deterministic 14-day SMARD seeder (with negative DE-LU prices), FastAPI core, and CI.
- [x] **M2 (`v0.2.0`)**: Curated 9-object SMARD schema catalog, multi-layer `sqlglot` PostgreSQL AST guardrail, transaction/timeout `ReadOnlyAnalyticsExecutor`, and dry-run `/api/v1/query/validate` endpoint.
- [x] **M3 (`v0.3.0`)**: LangGraph `StateGraph` agent with self-correction retry loop & security short-circuit, `mock`/`ollama`/`openai` LLM clients, PostgreSQL `agent_ops` trace store, optional self-hosted Langfuse exporter, REST observability APIs, and live Postgres 16 integration tests.
- [x] **M4 (`v0.4.0`)**: React 19 + Vite + TypeScript + Recharts UI (Ask Agent, SQL Sandbox Lab, Schema Explorer, Observability Dashboard), Docker Compose with `--profile langfuse` and `--profile local-llm`, Nginx proxy, and CI jobs.
- [x] **M5 (`v1.0.0`)**: Automated 16-case evaluation suite (`eval/eval.py`) with offline SQLite transpilation execution & CI gate (fixing `an-10` KPI routing bug discovered by evaluation), version bump, and recruiter-ready documentation.
