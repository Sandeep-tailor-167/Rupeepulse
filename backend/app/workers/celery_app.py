"""Celery application for background Gmail sync jobs."""
from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "rupeepulse",
    broker=settings.celery_broker_url,
    backend=settings.celery_broker_url,
    include=["app.workers.gmail_tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)
