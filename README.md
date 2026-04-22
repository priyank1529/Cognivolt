
# 🧠 CogniVault

**Your AI-Powered Second Brain**

*Captures saved content, auto-connects it into a knowledge graph, resurfaces it proactively, and turns it into concrete next steps — so nothing you save is ever forgotten.*

[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=next.js&logoColor=white)](https://nextjs.org)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16+pgvector-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![Celery](https://img.shields.io/badge/Celery-5.4-37814A?logo=celery&logoColor=white)](https://docs.celeryq.dev)
[![Supabase Auth](https://img.shields.io/badge/Supabase-Auth-3ECF8E?logo=supabase&logoColor=white)](https://supabase.com)

---

[Features](#-features) · [Architecture](#-architecture) · [Tech Stack](#-tech-stack) · [Getting Started](#-getting-started) · [API Reference](#-api-reference) · [Contributing](#-contributing)

</div>

---

## 📖 Overview

CogniVault is **not** a read-later app or a note-taking tool. It is a **close-the-loop** system — an AI-powered second brain that:

1. **Captures** content from any source (web articles, YouTube, Instagram, Twitter/X, LinkedIn, TikTok, PDFs, documents)
2. **Understands** it through a 5-agent AI processing pipeline
3. **Connects** it automatically into a personal knowledge graph
4. **Resurfaces** relevant content at the right moment via intelligent notifications
5. **Acts** on it by suggesting concrete, achievable next steps

> *Existing tools solve the capture problem. CogniVault solves the **intent decay** problem.*

---

## ✨ Features

### Core

| Feature | Description |
|---------|-------------|
| **Intentional Capture** | Save content with a quick note capturing *why* you saved it — your intent, preserved. |
| **Multi-Source Ingestion** | Web pages, YouTube, Instagram reels/profiles, Twitter threads, LinkedIn posts, TikTok videos, PDFs, documents, and more. |
| **Auto Knowledge Graph** | Every saved item is automatically linked to related content via semantic similarity, shared entities, tags, and projects. |
| **Chat With Your Brain** | Ask questions and get answers sourced entirely from *your own* saved content — not generic AI. |
| **Proactive Resurface** | Get notified when a new save connects to something you already have, a project you're working on, or a past conversation. |
| **Action Suggestions** | Every interaction ends with a concrete next step. Small, achievable, specific. |
| **Projects** | Living contexts — not folders. Content and conversations attach to projects, and projects have their own intelligence. |

### Post-Launch

- **Living Conversations** — Chat threads that receive new signals as new content is saved
- **Close the Loop Tracking** — Track action completion, surface incomplete actions
- **Weekly Digest** — Sunday summary of the week's saves and top action suggestions
- **Import Integrations** — Notion, browser bookmarks, Pocket, Instapaper, Matter
- **Full Data Export** — JSON + Markdown. You always own your data.

---

## 🏗 Architecture

### High-Level Overview

```
┌────────────────────┐          ┌────────────────────────────────────┐
│                    │          │            Backend                 │
│   Next.js 16       │◄────────►│          FastAPI                  │
│   Frontend         │  REST /  │                                   │
│   (React 19)       │   SSE    │  ┌─────────┐  ┌────────────────┐  │
│                    │          │  │  API v1  │  │  Celery Worker │  │
└────────────────────┘          │  │ Routers  │  │  (AI Pipeline) │  │
                                │  └────┬─────┘  └───────┬────────┘  │
         Supabase Auth          │       │                │           │
        ┌──────────┐            │  ┌────▼─────┐  ┌──────▼─────────┐ │
        │  JWT /   │◄───────────│  │  Repos   │  │    5 Agents    │ │
        │  JWKS    │            │  │  (DAL)   │  │  Extract →     │ │
        └──────────┘            │  └────┬─────┘  │  Summarise →   │ │
                                │       │        │  Entities →    │ │
                                │  ┌────▼─────┐  │  Classify →    │ │
                                │  │PostgreSQL│  │  Embed         │ │
                                │  │+pgvector │◄─┤                │ │
                                │  └──────────┘  └────────────────┘ │
                                │       ▲                           │
                                │  ┌────┴─────┐                    │
                                │  │  Redis   │ (broker + cache)   │
                                │  └──────────┘                    │
                                └────────────────────────────────────┘
```

### Backend Architecture

The backend follows a **layered architecture** with strict separation of concerns:

```
Request Flow:   Router → Dependency Injection → Repository → Database
AI Pipeline:    Celery Task → Agent → Repository → Database + pgvector
```

| Layer | Responsibility | Location |
|-------|---------------|----------|
| **API Routers** | HTTP handlers — thin, no business logic | `app/api/v1/` |
| **Schemas** | Pydantic v2 request/response validation | `app/schemas/` |
| **Dependencies** | FastAPI DI — `get_db`, `get_current_user` | `app/dependencies.py` |
| **Repositories** | ALL database queries — never in routers | `app/repositories/` |
| **Models** | SQLAlchemy 2.0 ORM models (one per domain) | `app/models/` |
| **Agents** | AI processing (5 agents, async) | `app/agents/` |
| **Workers** | Content extraction pipeline + platform pools | `app/workers/` |
| **Tasks** | Celery task definitions + pipeline chain | `app/tasks/` |
| **Core** | Security (Supabase JWT), exceptions, image utils | `app/core/` |

### AI Processing Pipeline

Every saved content item flows through a 7-step Celery chain:

```
┌──────────┐   ┌───────────┐   ┌───────────┐   ┌───────────┐   ┌───────────┐   ┌───────────┐   ┌───────────┐
│ Extract  │──▶│ Summarise │──▶│ Entities  │──▶│ Classify  │──▶│  Embed    │──▶│  Graph    │──▶│ Resurface │
│ Content  │   │  (GPT-4o  │   │ (Concepts │   │  (Action  │   │ (Gemini   │   │  (Auto-   │   │  (Match & │
│ (Multi-  │   │   Mini)   │   │   + NER)  │   │   Type)   │   │ Embed-    │   │   Link)   │   │  Notify)  │
│ platform)│   └───────────┘   └───────────┘   └───────────┘   │  ding-2)  │   └───────────┘   └───────────┘
└──────────┘                                                    └───────────┘
```

**Agents:**

| # | Agent | Model | Output |
|---|-------|-------|--------|
| 1 | **Extraction** | Platform-specific (Crawl4AI, yt-dlp, Instaloader, etc.) | Raw text, metadata, media |
| 2 | **Summarisation** | GPT-4o Mini | Dense summary of content |
| 3 | **Entity Extraction** | GPT-4o Mini | Concepts + entities (JSON) |
| 4 | **Action Classifier** | GPT-4o Mini | READ / EXPERIMENT / IMPLEMENT / SHARE |
| 5 | **Embedding Generator** | Gemini Embedding 2 | Content embedding (1536d) + Intent embedding (768d) |

**Content extraction supports:**

| Platform | Extractor | Method |
|----------|-----------|--------|
| Web pages | `crawl4ai` + `trafilatura` | Headless browser + fallback |
| YouTube | `yt-dlp` + `youtube-transcript-api` | Transcript + metadata |
| Instagram Reels | `instaloader` | Account pool with cooldown |
| Instagram Profiles | `instaloader` | Profile scraping with rate limiting |
| Twitter/X | `twscrape` | Thread extraction with depth limit |
| LinkedIn | `playwright` | Authenticated browser scraping |
| TikTok | `playwright` + `curl-cffi` | Video + caption extraction |
| Documents | `docling` | PDF, DOCX, PPTX, etc. |
| Audio/Video | `faster-whisper` / Groq Whisper | Transcription pipeline |

### Knowledge Graph

On every new graph node, 4 edge types are automatically created:

| Edge Type | Method | Threshold |
|-----------|--------|-----------|
| `semantic` | Cosine similarity of content embeddings | ≥ 0.78 |
| `shared_concept` | Shared extracted entities/concepts | ≥ 1 shared |
| `shared_tag` | Shared user-assigned tags | ≥ 1 shared |
| `shared_project` | Shared project assignment | ≥ 1 shared |

### Resurface Engine

The event-driven resurface engine runs after every new item is processed:

- **Graph Nodes** — similarity threshold 0.75, top-10
- **Conversations** — similarity threshold 0.70, top-5
- **Projects** — similarity threshold 0.72, top-3

When ≥ 2 matches are found, an LLM-generated notification is delivered (2 sentences + one concrete next step).

### Database Schema (Key Tables)

```sql
users            (id UUID, email, name, timezone, tier, preferred_model, onboarding_step)
content_items    (id, user_id, url, title, raw_text, summary, action_type, status, node_id)
graph_nodes      (id, user_id, content_item_id, summary, entities JSONB,
                  content_embedding vector(1536), intent_embedding vector(768))
graph_edges      (id, user_id, source_node_id, target_node_id, edge_type, weight,
                  UNIQUE(source, target, type))
conversations    (id, user_id, project_id, title, embedding_snapshot vector(1536))
messages         (id, conversation_id, role, content, source_item_ids UUID[])
projects         (id, user_id, name, description, description_embedding vector(1536))
actions          (id, user_id, content_item_id, conversation_id, description, status)
notifications    (id, user_id, type, title, body, related_content_ids UUID[])
```

**Vector indexes:** HNSW on `content_embedding`, `intent_embedding`, `embedding_snapshot`, `description_embedding`.

---

## 🛠 Tech Stack

### Backend

| Technology | Purpose |
|-----------|---------|
| **Python 3.13** | Runtime |
| **FastAPI** | Async REST API framework |
| **SQLAlchemy 2.0** (async) | ORM with async PostgreSQL support |
| **PostgreSQL 16** + **pgvector** | Relational DB + vector similarity search |
| **Alembic** | Database migrations |
| **Celery 5.4** + **Redis 7** | Distributed task queue for AI pipeline |
| **Flower** | Celery monitoring dashboard |
| **Pydantic v2** + **pydantic-settings** | Data validation + environment config |
| **Supabase** (JWKS / RS256) | Authentication — JWT verification via JWKS |
| **structlog** | Structured JSON logging |
| **Sentry** | Error tracking and monitoring |
| **uv** | Fast Python package management |

### AI / ML

| Technology | Purpose |
|-----------|---------|
| **Gemini Embedding 2** | Content (1536d) + intent (768d) embeddings |
| **GPT-4o Mini** | Pipeline agents (summarise, entities, classify) |
| **GPT-4o / Claude Sonnet / Gemini 1.5 Pro** | Chat (Pro tier — user-selectable) |
| **Crawl4AI** + **Trafilatura** | Web content extraction |
| **yt-dlp** + **YouTube Transcript API** | YouTube ingestion |
| **Instaloader** | Instagram extraction (account pool) |
| **twscrape** | Twitter/X thread extraction |
| **Playwright** | LinkedIn + TikTok browser automation |
| **Docling** | Document extraction (PDF, DOCX, etc.) |
| **faster-whisper** / **Groq** | Audio/video transcription |

### Frontend

| Technology | Purpose |
|-----------|---------|
| **Next.js 16** (App Router) | React framework with SSR/SSG |
| **React 19** | UI library |
| **TypeScript 5** | Type-safe development |
| **Tailwind CSS 4** | Utility-first styling |
| **Supabase SSR** | Client-side auth (session + token refresh) |
| **React Hook Form** + **Zod** | Form handling + validation |
| **Axios** | HTTP client |
| **Vitest** | Unit testing |

### Infrastructure

| Technology | Purpose |
|-----------|---------|
| **Docker** + **Docker Compose** | Local development environment |
| **Railway** | Cloud deployment (backend) |
| **Supabase** | Managed auth + (optional) hosted Postgres |

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.13+**
- **Node.js 20+** and **npm**
- **Docker** and **Docker Compose**
- **uv** — [install guide](https://docs.astral.sh/uv/getting-started/installation/)
- API keys: **Google AI** (Gemini), **OpenAI**, **Supabase** (project URL + keys)

### 1. Clone the Repository

```bash
git clone https://github.com/parekh-akhil/cognivault.git
cd cognivault
```

### 2. Environment Variables

```bash
cp .env.example .env
```

Edit `.env` and fill in the required values:

```bash
# Database (Docker will use these)
POSTGRES_USER=cognivault
POSTGRES_PASSWORD=your-secure-password
POSTGRES_DB=cognivault
DATABASE_URL=postgresql+asyncpg://cognivault:your-secure-password@localhost:5433/cognivault

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_PUBLISHABLE_KEY=pk_...
SUPABASE_SECRET_KEY=sk_...

# Redis
REDIS_URL=redis://localhost:6380/0

# LLM Providers
OPENAI_API_KEY=sk-...
GOOGLE_API_KEY=...

# App
ENVIRONMENT=development
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:3000
```

> ⚠️ **Never commit `.env`.** The `.gitignore` already excludes it.

Also copy the backend-specific env file:

```bash
cp backend/.env.example backend/.env
# or symlink: ln -s ../.env backend/.env
```

### 3. Start Infrastructure (Docker)

Start PostgreSQL (with pgvector) and Redis:

```bash
docker compose up -d db redis
```

This starts:
- **PostgreSQL** on `localhost:5433` (pgvector extension pre-installed)
- **Redis** on `localhost:6380`

### 4. Backend Setup

```bash
cd backend

# Install dependencies with uv
uv sync

# Run database migrations
uv run alembic upgrade head

# Start the API server
uv run uvicorn app.main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### 5. Start Celery Workers

In separate terminals:

```bash
# AI processing worker
cd backend && uv run celery -A app.tasks.celery_app worker --loglevel=info --concurrency=4

# Scheduled jobs (weekly digest)
cd backend && uv run celery -A app.tasks.celery_app beat --loglevel=info

# (Optional) Monitoring dashboard at http://localhost:5555
cd backend && uv run celery -A app.tasks.celery_app flower --port=5555
```

### 6. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start the development server
npm run dev
```

The frontend will be available at `http://localhost:3000`.

### 7. Full Stack via Docker Compose

Alternatively, run everything with Docker Compose:

```bash
# From project root — starts all services
docker compose up -d

# From backend/ — starts backend services + infra
cd backend && docker compose up -d
```

---

## 📡 API Reference

### Base URL

```
http://localhost:8000/api/v1
```

### Authentication

All endpoints require a Supabase JWT in the `Authorization` header:

```
Authorization: Bearer <jwt>
```

Tokens expire in 15 minutes. Refresh tokens rotate on use (30-day expiry) and are stored in httpOnly cookies.

### Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/auth/login` | Login with Supabase credentials |
| `POST` | `/auth/signup` | Create a new account |
| `GET` | `/users/me` | Get current user profile |
| `PATCH` | `/users/me` | Update user profile |
| `POST` | `/content/` | Save a new content item |
| `GET` | `/content/` | List content items (paginated) |
| `GET` | `/content/{id}` | Get a single content item |
| `DELETE` | `/content/{id}` | Delete a content item |
| `GET` | `/graph/nodes` | List graph nodes |
| `GET` | `/graph/edges` | List graph edges |
| `POST` | `/chat/` | Start a chat conversation |
| `GET` | `/chat/{id}/stream` | SSE streaming chat |
| `GET` | `/projects/` | List projects |
| `POST` | `/projects/` | Create a project |
| `GET` | `/actions/` | List action items |
| `PATCH` | `/actions/{id}` | Update action status |
| `GET` | `/notifications/` | List notifications |
| `GET` | `/health` | Health check |

### Response Format

```jsonc
// Single item
{ "data": { ... }, "message": "Success" }

// List (paginated)
{ "data": [ ... ], "total": 47, "page": 1, "page_size": 20 }

// Error
{ "error": "Not found", "detail": "...", "code": "CONTENT_NOT_FOUND" }
```

### Chat Streaming (SSE)

```
data: {"type": "token", "content": "Based"}
data: {"type": "sources", "items": [{"id": "uuid", "title": "..."}]}
data: {"type": "action", "content": "Run a RAG experiment..."}
data: {"type": "done"}
```

---

## 🧪 Testing

### Backend

```bash
cd backend

# Run all tests
uv run pytest

# Stop on first failure
uv run pytest -x

# Specific folder
uv run pytest tests/test_api/ -v

# Coverage report
uv run pytest --cov=app --cov-report=term-missing

# Filter by name
uv run pytest -k "test_user_scoping"
```

**Testing conventions:**
- All async tests use `pytest-asyncio`
- Celery tasks are mocked in API tests — no actual job enqueueing
- Every repository test asserts `user_id` filtering is applied
- Cross-user access returns 403 — tested explicitly

### Frontend

```bash
cd frontend

# Run tests
npm test

# Watch mode
npm run test:watch
```

### Linting & Type Checking

```bash
cd backend

# Lint
uv run ruff check app/

# Type check
uv run mypy app/
```

```bash
cd frontend

# Lint
npm run lint
```

---

## 📁 Project Structure

```
cognivault/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entry point, router registration
│   │   ├── config.py                # Settings via pydantic-settings
│   │   ├── database.py              # Async SQLAlchemy engine + session factory
│   │   ├── dependencies.py          # FastAPI DI: get_db, get_current_user
│   │   │
│   │   ├── api/v1/                  # Route handlers (thin — no business logic)
│   │   │   ├── auth.py              # Login, signup, token refresh
│   │   │   ├── content.py           # Content CRUD + ingestion trigger
│   │   │   ├── graph.py             # Knowledge graph queries
│   │   │   ├── projects.py          # Project management
│   │   │   ├── chat.py              # SSE streaming chat endpoint
│   │   │   ├── actions.py           # Action item tracking
│   │   │   ├── notifications.py     # Notification management
│   │   │   ├── admin.py             # Admin endpoints
│   │   │   ├── onboarding.py        # Onboarding flow
│   │   │   ├── avatar.py            # User avatar upload
│   │   │   ├── users.py             # User profile
│   │   │   ├── webhooks.py          # Supabase webhooks
│   │   │   ├── health.py            # Health check
│   │   │   └── import_.py           # Notion / bookmark import
│   │   │
│   │   ├── models/                  # SQLAlchemy ORM models
│   │   │   ├── user.py              # User + tier + preferences
│   │   │   ├── content.py           # ContentItem
│   │   │   ├── graph.py             # GraphNode + GraphEdge
│   │   │   ├── project.py           # Project
│   │   │   ├── onboarding.py        # Onboarding state
│   │   │   └── tag.py               # Tags
│   │   │
│   │   ├── schemas/                 # Pydantic v2 request/response schemas
│   │   ├── repositories/            # Database query layer (ALL queries here)
│   │   │
│   │   ├── agents/                  # AI processing agents
│   │   │   ├── client.py            # Shared LLM client factory
│   │   │   ├── summarisation.py     # Agent 2: GPT-4o Mini summariser
│   │   │   ├── entities.py          # Agent 3: concept + entity extraction
│   │   │   ├── classifier.py        # Agent 4: action type classifier
│   │   │   └── embeddings.py        # Agent 5: Gemini Embedding 2
│   │   │
│   │   ├── workers/                 # Content ingestion pipeline
│   │   │   └── pipeline/
│   │   │       ├── orchestrator.py   # Pipeline orchestration
│   │   │       ├── router.py         # URL → extractor routing
│   │   │       ├── normaliser.py     # Output normalisation
│   │   │       ├── instagram_pool.py # Instagram account pool
│   │   │       ├── twitter_pool.py   # Twitter account pool
│   │   │       └── extractors/       # Platform-specific extractors
│   │   │           ├── web.py        # Generic web extraction
│   │   │           ├── youtube.py    # YouTube videos
│   │   │           ├── instagram_reel.py
│   │   │           ├── instagram_profile.py
│   │   │           ├── twitter.py    # Twitter/X threads
│   │   │           ├── linkedin.py   # LinkedIn posts
│   │   │           ├── tiktok.py     # TikTok videos
│   │   │           └── file.py       # Document files
│   │   │
│   │   ├── tasks/                   # Celery task definitions
│   │   │   └── celery_app.py        # Celery app + Redis broker config
│   │   │
│   │   └── core/
│   │       ├── security.py          # Supabase JWKS/JWT validation
│   │       ├── exceptions.py        # Custom exception handlers
│   │       ├── webhook.py           # Webhook signature verification
│   │       └── image.py             # Image processing utilities
│   │
│   ├── alembic/                     # Database migrations
│   ├── tests/                       # Backend test suite
│   ├── Dockerfile                   # Multi-stage build (uv + python:3.13-slim)
│   ├── docker-compose.yml           # Backend-specific services
│   └── pyproject.toml               # Python dependencies + tool config
│
├── frontend/
│   ├── app/
│   │   ├── (authenticated)/         # Protected routes (dashboard, graph, chat)
│   │   ├── (onboarding)/            # Onboarding flow
│   │   ├── (public)/                # Public routes (login, signup)
│   │   ├── layout.tsx               # Root layout
│   │   └── globals.css              # Global styles
│   ├── components/                  # Reusable React components
│   │   ├── auth/                    # Auth forms + guards
│   │   ├── navigation/              # Navbar, sidebar
│   │   └── skeletons/               # Loading states
│   ├── hooks/                       # Custom React hooks
│   ├── lib/
│   │   ├── api/                     # API client + typed endpoints
│   │   ├── supabase/                # Supabase client (browser + server)
│   │   ├── middleware/              # Route decision logic
│   │   └── types/                   # TypeScript type definitions
│   ├── middleware.ts                # Next.js middleware (auth + routing)
│   ├── package.json
│   └── tsconfig.json
│
├── docs/                            # Product documentation
│   ├── business_prd.md              # Business strategy & product definition
│   ├── technical_prd.md             # Technical specification
│   ├── prd.md                       # Product requirements
│   ├── cognivault-backend-auth-prd.md
│   ├── cognivault-frontend-auth-prd.md
│   └── supabase-auth-implementation.md
│
├── ops/                             # Operations & deployment guides
├── docker-compose.yml               # Root compose (full-stack dev)
├── railway.toml                     # Railway deployment config
├── .env.example                     # Environment variable template
└── .gitignore
```

---

## 🔒 Security

### Authentication Flow

1. Users authenticate via **Supabase Auth** (email/password, OAuth providers)
2. Supabase issues a signed **JWT** (RS256)
3. The backend validates JWTs against Supabase's **JWKS endpoint** — no shared secret needed
4. JWKS keys are cached with TTL (600s) + stale grace (300s) for resilience
5. All API routes require a valid JWT via `Authorization: Bearer <token>`
6. Refresh tokens rotate on use (30-day expiry), stored in httpOnly cookies

### Data Isolation

**Every database query filters by `user_id` first.** This is a critical, non-negotiable rule:

```python
# ✅ CORRECT
query = select(ContentItem).where(
    ContentItem.user_id == current_user.id,  # ALWAYS first
    ContentItem.id == item_id
)

# ❌ WRONG — never query without user_id
query = select(ContentItem).where(ContentItem.id == item_id)
```

Cross-user access attempts return `403 Forbidden` and log a security event.

---

## ⚙️ Configuration

All configuration is managed via environment variables, loaded through `pydantic-settings`:

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DATABASE_URL` | ✅ | — | PostgreSQL connection string |
| `SUPABASE_URL` | ✅ | — | Supabase project URL |
| `SUPABASE_PUBLISHABLE_KEY` | ✅ | — | Client-safe Supabase key |
| `SUPABASE_SECRET_KEY` | ✅ | — | Server-side Supabase key |
| `REDIS_URL` | ❌ | `redis://localhost:6379/0` | Redis connection string |
| `OPENAI_API_KEY` | ✅ | — | OpenAI API key (pipeline agents) |
| `GOOGLE_API_KEY` | ✅ | — | Google AI key (Gemini embeddings) |
| `ANTHROPIC_API_KEY` | ❌ | — | Anthropic key (Pro chat option) |
| `GROQ_API_KEY` | ❌ | — | Groq Whisper (fast transcription) |
| `ENVIRONMENT` | ❌ | `development` | `development` or `production` |
| `LOG_LEVEL` | ❌ | `INFO` | Logging level |
| `CORS_ORIGINS` | ❌ | `http://localhost:3000` | Comma-separated allowed origins |
| `NOTION_CLIENT_ID` | ❌ | — | Notion OAuth integration |
| `NOTION_CLIENT_SECRET` | ❌ | — | Notion OAuth secret |
| `RESEND_API_KEY` | ❌ | — | Resend email service |
| `SENTRY_DSN` | ❌ | — | Sentry error tracking |

---

## 🚢 Deployment

### Railway (Production)

The project includes a `railway.toml` for one-click deployment:

```toml
[build]
builder = "dockerfile"
dockerfilePath = "Dockerfile"

[deploy]
startCommand = "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT"
healthcheckPath = "/health"
healthcheckTimeout = 30
restartPolicyType = "on_failure"
restartPolicyMaxRetries = 3
```

Migrations run automatically on deploy before the server starts.

### Docker

The backend uses a multi-stage Dockerfile for production:

1. **Builder stage** — installs dependencies with `uv sync --frozen --no-dev`
2. **Final stage** — copies only the venv + source code, runs as non-root `appuser`

```bash
# Build and start all services
docker compose up -d --build
```

---

## ⚠️ Known Gotchas

| Gotcha | Detail |
|--------|--------|
| **pgvector HNSW index** | Must be created after table creation, not inline. Use a separate Alembic migration. |
| **Intent vs content embeddings** | Intent = 768 dimensions, Content = 1536 dimensions. Different vector columns — never mix them in similarity search. |
| **Celery task visibility** | Set `task_track_started=True` in Celery config so pipeline status is queryable. |
| **Notion rate limit** | Notion API is limited to 3 req/s. Use `asyncio.sleep` between batches. |
| **SSE behind nginx** | Requires `X-Accel-Buffering: no` header for `StreamingResponse`. |
| **Cascade delete** | Follow the 15-step order defined in `docs/technical_prd.md §18`. Vector store deletion is async. |
| **Weekly digest timezone** | Each digest job checks if it's 8 AM in the user's local timezone before sending. |
| **Project description embedding** | Must be regenerated whenever `project.description` changes. |

---

## 📜 License

This project is proprietary and confidential. All rights reserved.

---

<div align="center">

**Built with ❤️ by [CogniVoltAI](https://cognivoltai.com)**

</div>
]]>
