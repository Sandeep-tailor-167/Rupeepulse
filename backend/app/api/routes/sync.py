"""SSE live events. Streams the profile snapshot, then forwards Redis
pub/sub events (gmail_sync_progress, transactions_updated, ...) published
by Celery workers / background syncs. Falls back to heartbeat-only mode
when Redis is unavailable."""
import asyncio
import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import SessionLocal, get_db
from app.database.models import User
from app.services.profile_service import profile_summary

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/events", tags=["events"])


def _redis_pubsub(user_id: int):
    """Return (redis_client, pubsub) subscribed to rp:user:{id}, or None."""
    try:
        import redis
        from app.core.config import get_settings
        r = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)
        r.ping()
        ps = r.pubsub(ignore_subscribe_messages=True)
        ps.subscribe(f"rp:user:{user_id}")
        return r, ps
    except Exception as exc:  # noqa: BLE001
        logger.debug("redis pubsub unavailable: %s", exc)
        return None


@router.get("/profile")
async def profile_events(request: Request, user: User = Depends(get_current_user)):
    async def stream():
        db = SessionLocal()
        try:
            snap = profile_summary(db, user.id)
            snap["profile_status"] = user.profile_status
            yield f"event: profile_updated\ndata: {json.dumps(snap, default=str)}\n\n"
        finally:
            db.close()

        sub = _redis_pubsub(user.id)
        loop = asyncio.get_running_loop()
        try:
            while True:
                if await request.is_disconnected():
                    break
                if sub is None:
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(15)
                    continue
                # Non-blocking-ish poll: wait up to 15s for a message.
                message = await loop.run_in_executor(
                    None, lambda: sub[1].get_message(timeout=15))
                if message and message.get("type") == "message":
                    try:
                        payload = json.loads(message["data"])
                        etype = payload.get("type", "event")
                        data = json.dumps(payload.get("data", {}), default=str)
                        yield f"event: {etype}\ndata: {data}\n\n"
                    except (ValueError, KeyError):
                        continue
                else:
                    yield ": heartbeat\n\n"
        finally:
            if sub is not None:
                try:
                    sub[1].close()
                    sub[0].close()
                except Exception:  # noqa: BLE001
                    pass

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
