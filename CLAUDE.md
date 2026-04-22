# CogniVoltAI — Second Brain Backend

Personal AI-powered second brain: captures saved content, auto-connects it into a knowledge graph, resurfaces it proactively, and turns it into concrete next steps via a chat interface.

**Stack:** FastAPI (Python 3.13) · SQLAlchemy 2.0 async · Celery + Redis · PostgreSQL + pgvector · LangChain · Supabase Auth

---

## Python Environment

Always use the backend venv at `/home/ubuntu/projects/cognivault/backend/.venv/bin/python` when running Python commands. Never use system Python or `uv run`.

```bash
/home/ubuntu/projects/cognivault/backend/.venv/bin/python script.py
/home/ubuntu/projects/cognivault/backend/.venv/bin/python -c "..."
```

Note: `/home/ubuntu/projects/cognivault/.venv` is test-only. The full runtime venv with all app dependencies is at `backend/.venv`.

---

## Commands

```bash
# Dev server
cd backend && uvicorn app.main:app --reload --port 8000

# Celery worker (AI processing pipeline)
cd backend && celery -A app.tasks.celery_app worker --loglevel=info

# Celery beat (scheduled jobs — weekly digest)
cd backend && celery -A app.tasks.celery_app beat --loglevel=info

# Database migrations
cd backend && alembic upgrade head
cd backend && alembic revision --autogenerate -m "description"

# Tests
cd backend && pytest
cd backend && pytest -x                          # stop on first failure
cd backend && pytest tests/test_api/ -v          # specific folder
cd backend && pytest --cov=app --cov-report=term-missing  # coverage

# Lint + type check
cd backend && ruff check app/
cd backend && mypy app/
```

---

## Directory Structure

```
app/
├── main.py                  # FastAPI app entry point, router registration
├── config.py                # Settings via pydantic-settings (env vars)
├── database.py              # Async SQLAlchemy engine + session factory
├── dependencies.py          # FastAPI DI: get_db, get_current_user
│
├── api/v1/                  # Route handlers — thin, no business logic
│   ├── auth.py
│   ├── content.py
│   ├── graph.py
│   ├── projects.py
│   ├── chat.py              # SSE streaming endpoint
│   ├── actions.py
│   ├── notifications.py
│   ├── import_.py
│   └── user.py
│
├── models/                  # SQLAlchemy ORM models (one file per domain)
│   ├── user.py
│   ├── content.py
│   ├── graph.py             # GraphNode + GraphEdge
│   ├── conversation.py      # Conversation + Message + ConversationSignal
│   ├── project.py
│   ├── action.py
│   └── notification.py
│
├── schemas/                 # Pydantic v2 request/response schemas
│
├── repositories/            # ALL database queries live here — never in routers
│   ├── content.py
│   ├── graph.py
│   ├── conversation.py
│   ├── project.py
│   └── user.py
│
├── agents/                  # AI processing pipeline (5 agents, run async)
│   ├── extraction.py        # Agent 1: content extraction (Playwright + BS4 + PyMuPDF)
│   ├── summarisation.py     # Agent 2: dense summary via GPT-4o mini
│   ├── entities.py          # Agent 3: concept + entity extraction (JSON output)
│   ├── classifier.py        # Agent 4: action type (READ/EXPERIMENT/IMPLEMENT/SHARE)
│   └── embeddings.py        # Agent 5: content embedding (1536d) + intent embedding (768d)
│
├── tasks/                   # Celery task definitions
│   ├── celery_app.py        # Celery app + Redis broker config
│   ├── pipeline.py          # Pipeline chain: extract→summarise→entities→classify→embed→graph→resurface
│   ├── resurface.py         # Event-driven resurface engine
│   └── digest.py            # Weekly digest (Celery beat, Sunday 8AM user TZ)
│
├── services/                # Business logic (orchestrates repos + agents)
│   ├── graph.py             # Auto-linking engine (4 edge types)
│   ├── resurface.py         # Similarity matching + notification generation
│   └── chat.py              # RAG pipeline + context window assembly
│
└── core/
    ├── security.py          # Supabase JWT validation middleware
    └── exceptions.py        # Custom exception handlers + error response format

alembic/                     # Migrations (auto-generate from models)
tests/
.env                         # Never commit — see .env.example
```

---

## Critical Rules

### 1. User scoping — NEVER skip

Every query MUST filter by `user_id` first. No exceptions.

```python
# CORRECT
query = select(ContentItem).where(
    ContentItem.user_id == current_user.id,  # ← ALWAYS first
    ContentItem.id == item_id
)

# WRONG — never query without user_id
query = select(ContentItem).where(ContentItem.id == item_id)
```

If `resource.user_id != current_user.id` → return 403, log security event.

### 2. Repository pattern — queries only in repositories

```python
# CORRECT — query in repository
class ContentRepository:
    async def get_by_user(self, user_id: str, filters: ContentFilters) -> list[ContentItem]:
        query = select(ContentItem).where(ContentItem.user_id == user_id)
        # apply filters...

# WRONG — query in router
@router.get("/content/{id}")
async def get_content(id: str, db: AsyncSession = Depends(get_db)):
    item = await db.execute(select(ContentItem).where(...))  # ← no
```

### 3. Async-first — no blocking calls in request path

All database operations use `await`. All agent calls are async. Capture is instant — AI processing happens in Celery workers, never in the request handler.

### 4. Dual-write after pipeline

After each content item is processed, write to both PostgreSQL (structured metadata) and pgvector (embeddings). These must stay in sync.

---

## AI Processing Pipeline

Every saved content item passes through this Celery chain:

```python
pipeline = chain(
    extract_content.s(content_item_id),   # Agent 1
    summarise_content.s(),                 # Agent 2
    extract_entities.s(),                  # Agent 3
    classify_action_type.s(),              # Agent 4
    generate_embeddings.s(),               # Agent 5
    create_graph_node.s(),                 # dual-write to DB + vector store
    trigger_resurface_check.s(),           # fire resurface engine
)
pipeline.apply_async()
```

**LLM routing:**
- Pipeline agents: GPT-4o mini (all tiers — fast, cheap, consistent)
- Chat (free tier): GPT-4o mini
- Chat (pro tier): user-selectable via `user.preferred_model` → `gpt-4o` / `claude-sonnet-4-6` / `gemini-1.5-pro`
- Embeddings: `text-embedding-3-small` — content embedding 1536 dims, intent embedding 768 dims

**Extraction fallback chain:** full content → metadata only → title only → flag for manual review

---

## Knowledge Graph — Auto-linking

On every new graph node, run 4-step edge creation:

| Step | Edge Type | Threshold |
|------|-----------|-----------|
| Cosine similarity of content embeddings | `semantic` | ≥ 0.78 |
| Shared extracted entities/concepts | `shared_concept` | ≥ 1 shared |
| Shared user-assigned tags | `shared_tag` | ≥ 1 shared |
| Shared project assignment | `shared_project` | ≥ 1 shared |

Deduplicate before insert. Update weight if higher-confidence edge found.

**Vector indexes:** HNSW on `content_embedding`, `intent_embedding`, `embedding_snapshot`, `description_embedding`.

---

## Resurface Engine — Matching Thresholds

```python
async def run_similarity_matching(new_item, user_id):
    node_matches, conv_matches, proj_matches = await asyncio.gather(
        search_graph_nodes(new_item.content_embedding, user_id),    # threshold 0.75, top-10
        search_conversations(new_item.content_embedding, user_id),  # threshold 0.70, top-5
        search_projects(new_item.content_embedding, user_id)        # threshold 0.72, top-3
    )
    if len(all_matches) >= 2:
        notification = await generate_notification(new_item, all_matches)
        await deliver_notification(user_id, notification)
```

Notification text: LLM-generated, 2 sentences, references specific content titles, ends with one concrete next step.

---

## API Conventions

**Response format:**
```json
// Single:  { "data": {...}, "message": "Success" }
// List:    { "data": [...], "total": 47, "page": 1, "page_size": 20 }
// Error:   { "error": "Not found", "detail": "...", "code": "CONTENT_NOT_FOUND" }
```

**Chat streaming:** SSE via `text/event-stream`
```
data: {"type": "token", "content": "Based"}
data: {"type": "sources", "items": [{"id": "uuid", "title": "..."}]}
data: {"type": "action", "content": "Run a RAG experiment..."}
data: {"type": "done"}
```

**Auth:** All routes require `Authorization: Bearer {jwt}` (Supabase JWT). Validate in middleware via `app/core/security.py`. Tokens expire in 15 minutes; refresh tokens rotate on use (30-day expiry), stored in httpOnly cookie.

---

## Environment Variables

```bash
# Database
DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/cognivault
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_KEY=your-service-key

# Redis / Celery
REDIS_URL=redis://localhost:6379/0

# LLM Providers
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=...

# Auth
SUPABASE_JWT_SECRET=your-jwt-secret

# App
ENVIRONMENT=development         # development | production
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:3000

# Notion Integration
NOTION_CLIENT_ID=...
NOTION_CLIENT_SECRET=...

# Email
RESEND_API_KEY=re_...

# Error Tracking
SENTRY_DSN=https://...
```

Copy `.env.example` → `.env`. Never commit `.env`.

---

## Database Schema (Key Tables)

```sql
users            (id UUID, email, name, timezone, tier, preferred_model, onboarding_step, created_at, deleted_at)
content_items    (id, user_id, url, title, raw_text, summary, action_type, extraction_quality, user_note, status, action_taken, node_id, created_at)
graph_nodes      (id, user_id, content_item_id, summary, entities JSONB, action_type, content_embedding vector(1536), intent_embedding vector(768), created_at)
graph_edges      (id, user_id, source_node_id, target_node_id, edge_type, weight, shared_entity, UNIQUE(source, target, type))
conversations    (id, user_id, project_id, title, embedding_snapshot vector(1536), new_signal_count, last_active_at)
messages         (id, conversation_id, role, content, action_suggestion, source_item_ids UUID[])
projects         (id, user_id, name, description, status, description_embedding vector(1536), created_at)
actions          (id, user_id, content_item_id, conversation_id, description, status, created_at, completed_at)
notifications    (id, user_id, type, title, body, related_content_ids UUID[], read_at, acted_at, dismissed_at)
```

---

## Testing

```bash
pytest                                      # run all tests
pytest tests/test_api/test_content.py -v    # single file
pytest -k "test_user_scoping"               # filter by name
pytest --cov=app --cov-report=term-missing  # coverage report
```

**Patterns:**
- Use `pytest-asyncio` for all async tests (`@pytest.mark.asyncio`)
- Mock Celery tasks in API tests — do not actually enqueue jobs
- Use a test database (separate from dev) — run `alembic upgrade head` in conftest
- Every repository test must assert `user_id` filtering is applied
- Test the 403 path: resource belonging to user A must not be accessible by user B

---

## Gotchas

- **pgvector HNSW index** must be created after table, not inline. Use a separate migration.
- **Celery task visibility** — use `task_track_started=True` in Celery config so pipeline status is queryable.
- **Notion import rate limit** — Notion API is limited to 3 req/s. Use `asyncio.sleep` between batches.
- **Intent embedding is 768d, content embedding is 1536d** — different vector columns, do not mix them in similarity search.
- **SSE streaming** — FastAPI's `StreamingResponse` with `media_type="text/event-stream"` requires `X-Accel-Buffering: no` header when behind nginx.
- **Cascade delete** must follow the 15-step order in `technical_prd.md §18`. Vector store deletion is async — mark deleted in DB immediately, purge from pgvector within 24h.
- **Weekly digest timezone** — store user timezone in `users.timezone`. Celery beat fires globally at midnight UTC; each digest job checks if it's 8AM in the user's local timezone before sending.
- **project.description_embedding** must be regenerated whenever `project.description` changes — hook this in the project update endpoint.
