"""SSE live profile events. Phase 1 returns the current snapshot then
heartbeats; Redis-backed worker events land in Phase 2+."""
import asyncio
import json
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import SessionLocal, get_db
from app.database.models import User
from app.services.profile_service import profile_summary

router = APIRouter(prefix="/events", tags=["events"])


@router.get("/profile")
async def profile_events(request: Request, user: User = Depends(get_current_user)):
    async def stream():
        # Snapshot first so reconnecting clients are never stale.
        db = SessionLocal()
        try:
            snap = profile_summary(db, user.id)
            snap["profile_status"] = user.profile_status
            yield f"event: profile_updated\ndata: {json.dumps(snap, default=str)}\n\n"
        finally:
            db.close()

        while True:
            if await request.is_disconnected():
                break
            yield ": heartbeat\n\n"
            await asyncio.sleep(15)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
