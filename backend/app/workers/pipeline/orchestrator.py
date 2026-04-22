"""
pipeline/orchestrator.py — Celery Pipeline Orchestration (T9)
=============================================================
Defines the Celery task chain that orchestrates the full ingestion flow.

Pipeline status progression:
    pending → extracting → normalising → summarising → ... → processed
                                          ↘ failed (at any stage)

Task chain:
    route_and_extract(content_item_id, url, file_path)
        → normalise_document(doc, content_item_id)
            → trigger_ai_pipeline(content_item_id)

Retry policy:
    ExtractionError: up to 3 retries with exponential backoff (2s, 8s, 32s)
    RateLimitError (Instagram): re-enqueue with 25-minute delay
    RateLimitError (Twitter):   re-enqueue with 15-minute delay
    All other IngestionErrors:  immediate fail (no retry)

Usage:
    # Enqueue from the API endpoint
    from app.workers.pipeline.orchestrator import run_ingestion_pipeline
    run_ingestion_pipeline.delay(
        content_item_id=str(item.id),
        url="https://...",
        file_path=None,
    )

    # Or as a chain (called internally):
    chain(
        route_and_extract.s(content_item_id, url, file_path),
        normalise_document.s(content_item_id),
        trigger_ai_pipeline.s(content_item_id),
    ).apply_async()
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from pathlib import Path

from celery import Task, chain, shared_task

from app.workers.pipeline.errors import (
    ExtractionError,
    IngestionError,
    RateLimitError,
    format_user_error_message,
    is_retryable,
)
from app.workers.pipeline.normaliser import DocumentNormaliser
from app.workers.pipeline.router import URLRouter
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Celery app reference — imported from existing app (avoids circular imports)
# ---------------------------------------------------------------------------
from app.tasks.celery_app import celery_app  # noqa: E402


# ---------------------------------------------------------------------------
# Helper: run async code from sync Celery task
# ---------------------------------------------------------------------------

def _run_async(coro: "object") -> "object":
    """Execute a coroutine from a synchronous Celery worker context.

    Celery tasks are synchronous. This helper creates a new event loop
    for each task execution rather than sharing one across tasks, which
    would cause race conditions in concurrent workers.

    Args:
        coro: An awaitable coroutine.

    Returns:
        The coroutine's return value.
    """
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop — create a fresh one (normal Celery worker path)
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)  # type: ignore[arg-type]
        finally:
            loop.close()
    else:
        # Already inside an async context — shouldn't happen in normal Celery
        # execution, but handle it by running in a thread to avoid nesting.
        import concurrent.futures

        loop = asyncio.new_event_loop()
        try:
            return (
                concurrent.futures.ThreadPoolExecutor(max_workers=1)
                .submit(loop.run_until_complete, coro)
                .result()
            )
        finally:
            loop.close()


# ---------------------------------------------------------------------------
# Helper: build account pools from env + Redis
# ---------------------------------------------------------------------------

def _build_pools() -> "tuple[object, object]":
    """Build Instagram and Twitter account pool instances.

    Both pools use Redis as the backing store. The Redis client is
    created fresh per task to avoid connection-sharing issues.

    Returns:
        Tuple of (InstagramAccountPool, TwitterAccountPool).
    """
    import redis

    from app.workers.pipeline.instagram_pool import InstagramAccountPool
    from app.workers.pipeline.twitter_pool import TwitterAccountPool

    redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    redis_client = redis.from_url(redis_url, decode_responses=False)

    return InstagramAccountPool(redis_client), TwitterAccountPool(redis_client)


# ---------------------------------------------------------------------------
# Task 1: route_and_extract
# ---------------------------------------------------------------------------

@celery_app.task(
    name="pipeline.route_and_extract",
    bind=True,
    max_retries=3,
    default_retry_delay=2,
    autoretry_for=(ExtractionError,),
    retry_backoff=True,
    retry_backoff_max=32,
    queue="ingestion",
    acks_late=True,
)
def route_and_extract(
    self: Task,
    content_item_id: str,
    url: str | None,
    file_path: str | None,
) -> dict[str, object]:
    """Celery task: classify the input and run the correct extractor.

    This is the first task in the pipeline chain. It:
      1. Updates content_item.status → "extracting"
      2. Classifies the URL or file type via URLRouter
      3. Instantiates the correct extractor
      4. Runs extraction and returns the CanonicalDocument as a dict
         (JSON-serialisable for Celery result backend)

    Args:
        content_item_id: String UUID of the content_item record.
        url:             Source URL (None for file uploads).
        file_path:       Path to uploaded file (None for URL captures).

    Returns:
        Dict representation of CanonicalDocument (passed to next task via chain).

    Raises:
        ExtractionError: Retried up to 3× with exponential backoff.
        RateLimitError:  Triggers account rotation + delayed re-enqueue.
    """
    item_id = uuid.UUID(content_item_id)
    logger.info("route_and_extract: starting for content_item=%s", item_id)

    # Update status to "extracting"
    _run_async(_update_status(item_id, "extracting"))

    instagram_pool, twitter_pool = _build_pools()
    router = URLRouter()

    try:
        if file_path:
            # File upload path
            path = Path(file_path)
            original_filename = path.name
            source_type = router.classify_file(original_filename)
            extractor = router.get_extractor(
                source_type, item_id, _get_user_id(item_id)
            )
            doc: CanonicalDocument = _run_async(
                extractor.extract_file(path, source_type, original_filename)  # type: ignore[attr-defined]
            )
        else:
            # URL capture path
            assert url is not None, "url must be provided when file_path is None"
            source_type = router.classify_url(url)
            extractor = router.get_extractor(
                source_type, item_id, _get_user_id(item_id),
                instagram_pool=instagram_pool,
                twitter_pool=twitter_pool,
            )
            doc = _run_async(extractor.extract(url))

        logger.info(
            "route_and_extract: completed content_item=%s quality=%s words=%d",
            item_id, doc.extraction_quality, doc.word_count,
        )
        return doc.model_dump(mode="json")

    except RateLimitError as exc:
        logger.warning(
            "route_and_extract: rate limit on platform=%s → delayed re-enqueue",
            exc.platform,
        )
        # Re-enqueue with platform-specific delay
        delay_minutes = (
            int(os.environ.get("CELERY_INSTAGRAM_DELAY_MINUTES", "25"))
            if exc.platform == "instagram"
            else int(os.environ.get("CELERY_TWITTER_DELAY_MINUTES", "15"))
        )
        route_and_extract.apply_async(
            args=[content_item_id, url, file_path],
            countdown=delay_minutes * 60,  # seconds
            queue="ingestion",
        )
        # Return a placeholder — pipeline chain won't continue for this attempt
        return {"_rate_limited": True, "content_item_id": content_item_id}

    except IngestionError as exc:
        if is_retryable(exc):
            raise  # Celery autoretry handles this
        # Non-retryable: fail immediately with user-readable message
        user_msg = format_user_error_message(exc)
        _run_async(_mark_failed(item_id, user_msg))
        logger.error(
            "route_and_extract: non-retryable failure for %s: %s", item_id, exc
        )
        raise  # Surface to Celery for on_failure hook


# ---------------------------------------------------------------------------
# Task 2: normalise_document
# ---------------------------------------------------------------------------

@celery_app.task(
    name="pipeline.normalise_document",
    bind=True,
    max_retries=2,
    queue="ingestion",
)
def normalise_document(
    self: Task,
    raw_doc_dict: dict[str, object],
    content_item_id: str,
) -> str:
    """Celery task: normalise the CanonicalDocument and save to the DB.

    Receives the raw CanonicalDocument dict from route_and_extract and:
      1. Checks if previous task was rate-limited (skips if so)
      2. Reconstructs the CanonicalDocument from the dict
      3. Runs DocumentNormaliser to sanitise, truncate, set needs_chunking
      4. Persists to content_items (extracted_data, quality, source_type, status)
      5. Updates status → "summarising"

    Args:
        raw_doc_dict:    Dict output from route_and_extract.
        content_item_id: String UUID of the content_item.

    Returns:
        content_item_id string (passed to trigger_ai_pipeline via chain).
    """
    # If previous task was rate-limited, skip this task silently
    if raw_doc_dict.get("_rate_limited"):
        logger.info("normalise_document: skipping — previous task rate-limited")
        return content_item_id

    item_id = uuid.UUID(content_item_id)
    logger.info("normalise_document: normalising for content_item=%s", item_id)

    # Reconstruct CanonicalDocument from the dict
    doc = CanonicalDocument.model_validate(raw_doc_dict)

    # Normalise
    normaliser = DocumentNormaliser()
    try:
        normalised = normaliser.normalise(doc)
    except Exception as exc:
        logger.error("Normalisation failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Normalisation error: {exc}"))
        raise

    # Persist to DB
    _run_async(_save_normalised(normalised, item_id))

    logger.info(
        "normalise_document: saved content_item=%s status=summarising", item_id
    )
    return content_item_id


# ---------------------------------------------------------------------------
# Task 3: trigger_ai_pipeline
# ---------------------------------------------------------------------------

@celery_app.task(
    name="pipeline.trigger_ai_pipeline",
    bind=True,
    queue="ingestion",
)
def trigger_ai_pipeline(
    self: Task,
    content_item_id: str,
) -> dict[str, object]:
    """Celery task: bridge between ingestion (Phase 1) and AI pipeline (Phase 2).

    Fetches the normalised content item from the DB, builds the initial context
    dict, and enqueues the Phase 2 chain: summarise → entities → classify →
    embed → create_graph_node.

    Args:
        content_item_id: String UUID of the content_item.

    Returns:
        Dict with {"status": "ai_pipeline_triggered", "content_item_id": ...}.
    """
    logger.info(
        "trigger_ai_pipeline: extraction complete for %s — enqueueing AI pipeline",
        content_item_id,
    )

    ctx = _run_async(_build_ai_ctx(content_item_id))

    chain(
        summarise_content.s(ctx),
        extract_entities_task.s(),
        classify_action_type_task.s(),
        generate_embeddings_task.s(),
        create_graph_node.s(),
    ).apply_async(queue="ai_pipeline")

    return {"status": "ai_pipeline_triggered", "content_item_id": content_item_id}


# ---------------------------------------------------------------------------
# Phase 2 AI pipeline tasks
# ---------------------------------------------------------------------------

@celery_app.task(
    name="ai.summarise_content",
    bind=True,
    max_retries=2,
    queue="ai_pipeline",
)
def summarise_content(self: Task, ctx: dict[str, object]) -> dict[str, object]:
    """Generate a 50-80 word summary of the article's raw text.

    Args:
        ctx: Pipeline context dict containing content_item_id, raw_text,
             title, needs_chunking, and user_id.

    Returns:
        ctx with "summary" key added.
    """
    from app.agents.summarisation import summarise as _summarise

    item_id = uuid.UUID(str(ctx["content_item_id"]))
    _run_async(_update_status(item_id, "summarising"))

    raw_text = str(ctx.get("raw_text") or "")
    title = str(ctx["title"]) if ctx.get("title") else None
    needs_chunking = bool(ctx.get("needs_chunking", False))
    user_note = str(ctx["user_note"]) if ctx.get("user_note") else None

    logger.info("summarise_content: starting for %s (chunking=%s)", item_id, needs_chunking)
    try:
        summary = _run_async(_summarise(raw_text, title, needs_chunking, user_note))
    except Exception as exc:
        logger.error("summarise_content: failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Summarisation failed: {exc}"))
        raise

    ctx["summary"] = summary
    logger.info("summarise_content: done for %s (%d words)", item_id, len(summary.split()))
    return ctx


@celery_app.task(
    name="ai.extract_entities_task",
    bind=True,
    max_retries=2,
    queue="ai_pipeline",
)
def extract_entities_task(self: Task, ctx: dict[str, object]) -> dict[str, object]:
    """Extract structured entities (concepts, tools, people, orgs, topics).

    Args:
        ctx: Pipeline context dict. Expects "raw_text" and "summary".

    Returns:
        ctx with "entities" key added (dict with 5 category lists).
    """
    from app.agents.entities import extract_entities as _extract_entities

    item_id = uuid.UUID(str(ctx["content_item_id"]))
    _run_async(_update_status(item_id, "extracting_entities"))

    raw_text = str(ctx.get("raw_text") or "")
    summary = str(ctx.get("summary") or "")
    user_note = str(ctx["user_note"]) if ctx.get("user_note") else None

    logger.info("extract_entities_task: starting for %s", item_id)
    try:
        entities = _run_async(_extract_entities(raw_text, summary, user_note))
    except Exception as exc:
        logger.error("extract_entities_task: failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Entity extraction failed: {exc}"))
        raise

    ctx["entities"] = entities
    return ctx


@celery_app.task(
    name="ai.classify_action_type_task",
    bind=True,
    max_retries=2,
    queue="ai_pipeline",
)
def classify_action_type_task(self: Task, ctx: dict[str, object]) -> dict[str, object]:
    """Classify the content item into READ | EXPERIMENT | IMPLEMENT | SHARE.

    Args:
        ctx: Pipeline context dict. Expects "summary" and "entities".

    Returns:
        ctx with "action_type" and "confidence" keys added.
    """
    from app.agents.classifier import classify_action_type as _classify

    item_id = uuid.UUID(str(ctx["content_item_id"]))
    _run_async(_update_status(item_id, "classifying"))

    summary = str(ctx.get("summary") or "")
    entities: dict[str, list[str]] = ctx.get("entities") or {}  # type: ignore[assignment]
    user_note = str(ctx["user_note"]) if ctx.get("user_note") else None

    logger.info("classify_action_type_task: starting for %s", item_id)
    try:
        action_type, confidence = _run_async(_classify(summary, entities, user_note))
    except Exception as exc:
        logger.error("classify_action_type_task: failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Classification failed: {exc}"))
        raise

    ctx["action_type"] = action_type
    ctx["confidence"] = confidence
    logger.info(
        "classify_action_type_task: %s → %s (%.2f)", item_id, action_type, confidence
    )
    return ctx


@celery_app.task(
    name="ai.generate_embeddings_task",
    bind=True,
    max_retries=2,
    queue="ai_pipeline",
)
def generate_embeddings_task(self: Task, ctx: dict[str, object]) -> dict[str, object]:
    """Generate content_embedding (1536d) and intent_embedding (768d).

    Args:
        ctx: Pipeline context dict. Expects "raw_text" and "action_type".

    Returns:
        ctx with "content_embedding" and "intent_embedding" keys added.
    """
    from app.agents.embeddings import generate_embeddings as _gen_embeddings

    item_id = uuid.UUID(str(ctx["content_item_id"]))
    _run_async(_update_status(item_id, "embedding"))

    raw_text = str(ctx.get("raw_text") or "")
    action_type = str(ctx.get("action_type") or "READ")

    logger.info("generate_embeddings_task: starting for %s", item_id)
    try:
        content_emb, intent_emb = _run_async(_gen_embeddings(raw_text, action_type))
    except Exception as exc:
        logger.error("generate_embeddings_task: failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Embedding generation failed: {exc}"))
        raise

    ctx["content_embedding"] = content_emb
    ctx["intent_embedding"] = intent_emb
    logger.info(
        "generate_embeddings_task: done for %s (%dd + %dd)",
        item_id, len(content_emb), len(intent_emb),
    )
    return ctx


@celery_app.task(
    name="ai.create_graph_node",
    bind=True,
    max_retries=2,
    queue="ai_pipeline",
)
def create_graph_node(self: Task, ctx: dict[str, object]) -> dict[str, object]:
    """Write the GraphNode row and mark the content item as processed.

    Persists all AI pipeline outputs (summary, entities, action_type, embeddings)
    to graph_nodes and updates content_items with the node_id and final status.

    Args:
        ctx: Fully populated pipeline context dict.

    Returns:
        ctx with "node_id" added and status updated to "processed".
    """
    item_id = uuid.UUID(str(ctx["content_item_id"]))
    logger.info("create_graph_node: persisting for %s", item_id)

    try:
        node_id = _run_async(_persist_graph_node(ctx, item_id))
    except Exception as exc:
        logger.error("create_graph_node: failed for %s: %s", item_id, exc)
        _run_async(_mark_failed(item_id, f"Graph node creation failed: {exc}"))
        raise

    ctx["node_id"] = str(node_id)
    logger.info("create_graph_node: done for %s → node_id=%s", item_id, node_id)
    return ctx


# ---------------------------------------------------------------------------
# Public entry point: run_ingestion_pipeline
# ---------------------------------------------------------------------------

@celery_app.task(
    name="pipeline.run_ingestion_pipeline",
    queue="ingestion",
)
def run_ingestion_pipeline(
    content_item_id: str,
    url: str | None = None,
    file_path: str | None = None,
) -> object:
    """Top-level entry point: enqueue the full ingestion task chain.

    Called from the API endpoint immediately after the content_item is
    created. The chain runs asynchronously — this function returns
    immediately after enqueueing.

    Args:
        content_item_id: String UUID of the newly created content_item.
        url:             Source URL for URL-capture mode.
        file_path:       Temp file path for file-upload mode.

    Returns:
        Celery AsyncResult representing the whole chain.
    """
    logger.info(
        "run_ingestion_pipeline: enqueueing chain for content_item=%s url=%s",
        content_item_id, url or file_path,
    )
    ingestion_chain = chain(
        route_and_extract.s(content_item_id, url, file_path),
        normalise_document.s(content_item_id),
        trigger_ai_pipeline.s(),
    )
    return ingestion_chain.apply_async(queue="ingestion")


# ---------------------------------------------------------------------------
# Private async DB helpers (called via _run_async in sync tasks)
# ---------------------------------------------------------------------------

async def _update_status(content_item_id: uuid.UUID, status: str) -> None:
    """Update content_item.status in the database.

    Args:
        content_item_id: PK to update.
        status:          New status string.
    """
    from sqlalchemy import update

    from app.database import worker_session_factory as async_session_factory
    from app.models.content import ContentItem

    async with async_session_factory() as session:
        await session.execute(
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(status=status)
        )
        await session.commit()


async def _mark_failed(content_item_id: uuid.UUID, error_message: str) -> None:
    """Mark content_item as failed with a user-readable error message.

    Args:
        content_item_id: PK to update.
        error_message:   Human-readable failure description.
    """
    from sqlalchemy import update

    from app.database import worker_session_factory as async_session_factory
    from app.models.content import ContentItem

    async with async_session_factory() as session:
        await session.execute(
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(status="failed", error_message=error_message[:1000])
        )
        await session.commit()


async def _save_normalised(doc: CanonicalDocument, content_item_id: uuid.UUID) -> None:
    """Persist a normalised CanonicalDocument to the database.

    Delegates to DocumentNormaliser.save_to_db().

    Args:
        doc:             Normalised CanonicalDocument.
        content_item_id: FK to content_items.
    """
    from app.database import worker_session_factory as async_session_factory

    normaliser = DocumentNormaliser()
    async with async_session_factory() as session:
        await normaliser.save_to_db(doc, session, content_item_id)


def _get_user_id(content_item_id: uuid.UUID) -> uuid.UUID:
    """Fetch the user_id for a content_item synchronously.

    Required to pass user_id to extractor constructors, which need it
    for CanonicalDocument construction.

    Args:
        content_item_id: PK to look up.

    Returns:
        The user_id UUID.
    """
    async def _async_get() -> uuid.UUID:
        from sqlalchemy import select

        from app.database import worker_session_factory as async_session_factory
        from app.models.content import ContentItem

        async with async_session_factory() as session:
            result = await session.execute(
                select(ContentItem.user_id).where(ContentItem.id == content_item_id)
            )
            return result.scalar_one()

    return _run_async(_async_get())


async def _build_ai_ctx(content_item_id: str) -> dict[str, object]:
    """Fetch the content item fields needed to start the Phase 2 AI pipeline.

    Returns a context dict that is passed as the first argument to
    summarise_content and threaded through all subsequent AI tasks.

    Args:
        content_item_id: String UUID of the content_item.

    Returns:
        Dict with keys: content_item_id, user_id, raw_text, title, needs_chunking.
    """
    from sqlalchemy import select

    from app.database import worker_session_factory as async_session_factory
    from app.models.content import ContentItem

    item_id = uuid.UUID(content_item_id)

    async with async_session_factory() as session:
        result = await session.execute(
            select(
                ContentItem.user_id,
                ContentItem.raw_text,
                ContentItem.title,
                ContentItem.needs_chunking,
                ContentItem.user_note,
            ).where(ContentItem.id == item_id)
        )
        row = result.one()

    return {
        "content_item_id": content_item_id,
        "user_id": str(row.user_id),
        "raw_text": row.raw_text or "",
        "title": row.title,
        "needs_chunking": row.needs_chunking,
        "user_note": row.user_note,
    }


async def _persist_graph_node(ctx: dict[str, object], content_item_id: uuid.UUID) -> uuid.UUID:
    """Create a GraphNode row and update the content item's node_id + status.

    Args:
        ctx:             Fully populated pipeline context dict.
        content_item_id: PK of the parent content item.

    Returns:
        The newly created GraphNode's UUID.
    """
    from sqlalchemy import update

    from app.database import worker_session_factory as async_session_factory
    from app.models.content import ContentItem
    from app.models.graph import GraphNode

    user_id = uuid.UUID(str(ctx["user_id"]))
    summary = ctx.get("summary")
    entities = ctx.get("entities")
    action_type = ctx.get("action_type")
    content_embedding = ctx.get("content_embedding")
    intent_embedding = ctx.get("intent_embedding")

    async with async_session_factory() as session:
        node = GraphNode(
            user_id=user_id,
            content_item_id=content_item_id,
            summary=summary,
            entities=entities,
            action_type=action_type,
            content_embedding=content_embedding,
            intent_embedding=intent_embedding,
        )
        session.add(node)
        await session.flush()  # assigns node.id

        # Update the parent content item: set node_id, action_type, summary, status
        await session.execute(
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(
                node_id=node.id,
                action_type=action_type,
                summary=summary,
                status="processed",
            )
        )
        await session.commit()
        return node.id
