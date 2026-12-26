"""Celery application — used when REDIS_URL + USE_CELERY are configured.

Run worker:   celery -A app.workers.celery_app worker -l info
Run scheduler: celery -A app.workers.celery_app beat -l info
"""
from datetime import timedelta

from celery import Celery

from app.core.config import get_settings

s = get_settings()

celery_app = Celery(
    "rupeepulse",
    broker=s.redis_url or "redis://localhost:6379/0",
    backend=s.redis_url or "redis://localhost:6379/0",
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "poll-gmail-accounts": {
            "task": "app.workers.tasks.scan_all_active",
            "schedule": timedelta(seconds=max(60, s.sync_poll_interval_seconds)),
        },
    },
)
