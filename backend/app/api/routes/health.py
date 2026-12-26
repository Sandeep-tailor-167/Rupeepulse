import logging

from fastapi import APIRouter

from app.core.config import get_settings

log = logging.getLogger("health")
router = APIRouter(tags=["health"])


@router.get("/api/health")
def health():
    from app.services.ollama_service import ensure_running, is_running

    ollama_up = ensure_running()
    return {
        "status": "ok",
        "ollama": "up" if (ollama_up or is_running()) else "down",
        "model": get_settings().ollama_model,
    }
