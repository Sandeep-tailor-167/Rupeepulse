import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, budgets, chat, finance, gmail, health, insights, profile, transactions
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables + seed categories (idempotent; Alembic added in later phase).
    try:
        from app.database.connection import Base, SessionLocal, engine
        import app.database.models.all  # noqa: F401 - register models
        from app.database.models import Category
        from app.services.category_service import CATEGORIES

        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            existing = {c.name for c in db.query(Category).all()}
            for name in CATEGORIES:
                if name not in existing:
                    db.add(Category(name=name))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        log.warning("DB init failed: %s", e)
    # Auto-start Ollama so the LLM is always available with the server.
    try:
        from app.services.ollama_service import ensure_running
        ensure_running()
    except Exception as e:
        log.warning("Ollama autostart failed: %s", e)
    yield


app = FastAPI(title="RupeePulse API", version="0.1.0", lifespan=lifespan)

s = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=s.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(gmail.router)
app.include_router(transactions.router)
app.include_router(finance.router)
app.include_router(budgets.router)
app.include_router(chat.router)
app.include_router(insights.router)
app.include_router(profile.router)

# Serve the vanilla-JS frontend (same origin → relative /api calls work).
from pathlib import Path
from fastapi.staticfiles import StaticFiles

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


@app.get("/")
def root():
    return {"app": "RupeePulse", "docs": "/docs"}
