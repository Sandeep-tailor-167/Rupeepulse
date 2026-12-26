"""Per-user SSE event bus.

Local in-process queues always work. When REDIS_URL is configured, events are
also published to Redis pub/sub so workers in other processes (Celery) reach
the API's SSE streams — `redis_listener()` bridges a Redis channel into a
local queue for the SSE endpoint.
"""
import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

from app.core.config import get_settings

log = logging.getLogger("events")

_queues: dict[int, list[asyncio.Queue]] = defaultdict(list)


def _channel(user_id: int) -> str:
    return f"rp:events:{user_id}"


def _redis_client():
    url = get_settings().redis_url
    if not url:
        return None
    try:
        import redis
        return redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
    except Exception as e:
        log.warning("redis unavailable: %s", e)
        return None


def publish(user_id: int, event: str, data: dict[str, Any]) -> None:
    payload = json.dumps({"event": event, "data": data})
    for q in list(_queues.get(user_id, [])):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass
    r = _redis_client()
    if r is not None:
        try:
            r.publish(_channel(user_id), payload)
        except Exception as e:
            log.warning("redis publish failed: %s", e)
        finally:
            try:
                r.close()
            except Exception:
                pass


async def redis_listener(user_id: int, q: asyncio.Queue) -> None:
    """Forward Redis pub/sub messages for a user into a local asyncio.Queue."""
    import redis.asyncio as aioredis

    r = aioredis.from_url(get_settings().redis_url)
    pubsub = r.pubsub()
    await pubsub.subscribe(_channel(user_id))
    try:
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            try:
                q.put_nowait(msg["data"].decode())
            except asyncio.QueueFull:
                pass
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.warning("redis listener for user %s ended: %s", user_id, e)
    finally:
        try:
            await pubsub.unsubscribe(_channel(user_id))
            await r.aclose()
        except Exception:
            pass


def subscribe(user_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=500)
    _queues[user_id].append(q)
    return q


def unsubscribe(user_id: int, q: asyncio.Queue) -> None:
    if q in _queues.get(user_id, []):
        _queues[user_id].remove(q)
