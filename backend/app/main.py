"""RupeePulse API entrypoint."""
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    accounts,
    advisor,
    auth,
    budgets,
    gmail,
    income,
    profile,
    savings,
    subscriptions,
    sync,
    transactions,
)
from app.core.logging import setup_logging

setup_logging()

app = FastAPI(title="RupeePulse API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten for production deployment
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth, gmail, transactions, accounts, income, budgets, savings,
          subscriptions, profile, sync, advisor):
    app.include_router(r.router, prefix="/api")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.exception_handler(SQLAlchemyError)
async def db_error_handler(request: Request, exc: SQLAlchemyError):
    """Return a clean 503 instead of a raw traceback when the DB is down
    or credentials are wrong — the frontend shows detail as-is."""
    logging.getLogger("rupeepulse").error("database error on %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Database unavailable — check the MySQL connection in backend/.env"},
    )


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "rupeepulse"}


# Serve the vanilla frontend (mounted last so /api routes win).
_frontend = Path(__file__).resolve().parents[2] / "frontend"
if _frontend.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="frontend")
