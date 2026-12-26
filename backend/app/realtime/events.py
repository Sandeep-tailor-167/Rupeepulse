"""Realtime event fan-out: publishes pipeline/sync events to Redis
pub/sub channels `rp:user:{user_id}`; the SSE endpoint subscribes and
forwards them to the browser.

Redis is optional — every function degrades gracefully when it's down so
the app still works for manual sync without workers.
"""
import json
import logging

logger = logging.getLogger(__name__)

_channel = None
_pubsub = None


def _redis():
    global _channel
    if _channel is not None:
        return _channel
    try:
        import redis
        from app.core.config import get_settings
        _channel = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)
        _channel.ping()
        return _channel
    except Exception as exc:  # noqa: BLE001
        logger.debug("redis unavailable: %s", exc)
        _channel = False
        return None


def publish_event(user_id: int, event_type: str, data: dict) -> None:
    r = _redis()
    if not r:
        return
    try:
        r.publish(f"rp:user:{user_id}", json.dumps({
            "type": event_type, "data": data,
        }))
    except Exception as exc:  # noqa: BLE001
        logger.debug("publish failed: %s", exc)


def publish_sync_progress(user_id: int, gmail_account_id: int, stats: dict) -> None:
    publish_event(user_id, "gmail_sync_progress", {
        "gmail_account_id": gmail_account_id, **stats,
    })
