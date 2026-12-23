"""RupeePulse API entrypoint."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import (
    accounts,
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
          subscriptions, profile, sync):
    app.include_router(r.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "rupeepulse"}


# Serve the vanilla frontend (mounted last so /api routes win).
_frontend = Path(__file__).resolve().parents[2] / "frontend"
if _frontend.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="frontend")
