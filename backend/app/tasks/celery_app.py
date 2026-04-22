from celery import Celery
from kombu import Queue

from app.config import settings

celery_app = Celery(
    "cognivault",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.celery_app",
        "app.workers.pipeline.orchestrator",  # ingestion + AI pipeline tasks
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,          # pipeline status queryable via AsyncResult
    broker_connection_retry_on_startup=True,
    # Declare both queues explicitly so workers can consume from either
    task_queues=(
        Queue("ingestion"),    # Phase 1: extraction, normalisation
        Queue("ai_pipeline"),  # Phase 2: summarise, entities, classify, embed, graph
    ),
    task_default_queue="ingestion",
    # Route tasks to the correct queue by name prefix
    task_routes={
        "pipeline.*": {"queue": "ingestion"},
        "ai.*": {"queue": "ai_pipeline"},
    },
)


@celery_app.task(name="app.tasks.debug.ping")
def ping() -> dict:
    """Health-check task — verifies broker + worker connectivity.

    Usage:
        from app.tasks.celery_app import ping
        result = ping.delay()
        print(result.get(timeout=5))  # {"pong": True}
    """
    return {"pong": True}
