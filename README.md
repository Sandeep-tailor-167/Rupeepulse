# RupeePulse

AI-powered personal financial intelligence platform — Indian Rupee (INR) focused.
Understand your money. Predict your spending. Control your financial future.

**Stack:** FastAPI + SQLAlchemy + MySQL · vanilla HTML/CSS/JS frontend · Celery + Redis · Gmail API · Granite 4.2:3B via Ollama.

## Status — Phase 6

### Phase 4–6 (latest)

- **Live SSE everywhere** — sync progress, `transactions_updated`, `sync_completed/failed`, and `profile_updated` snapshots stream to Dashboard and Profile; manual transaction create/category-correction also publishes updates.
- **Odometer animations** — greeting total, donut center, wallet stats animate via `RP.anim.animateNumber` (respect `prefers-reduced-motion`).
- **Profile status lifecycle** — `INITIAL → SYNCING → ACTIVE` driven by the sync pipeline; dashboard greeting reflects it.
- **Advisory agent** (`POST /api/advisor/ask`, `services/advisor_service.py`) — deterministic what-if answers over live data: "why did I spend more", "reduce X by N%", "save ₹N every day", "can I afford ₹X", plus a Granite (Ollama) fallback for free-form questions. Dashboard advisor chips submit real queries.
- **Sync pipeline fixes** — `discover_message_ids` module bug fixed, Celery dispatch now probes Redis with a 1s ping before `send_task` (no more ~80s stall), profile status + events wired into `run_sync_for_account`.
- **Hardening** — security headers middleware (nosniff, DENY framing, referrer/permissions policy), clean 503 on DB failure.

### Phase 3

- **Recurring auto-detection** (`services/recurring_detection.py`) — after every sync, repeated same-merchant/same-amount debits (≥2 occurrences over ≥14 days, consistent weekly/monthly/quarterly/yearly cadence) become `candidate` bills in Profile → Bills; matching transactions get linked and show the Recurring/Bill tag. `POST /api/subscriptions/detect` runs it manually.
- **Granite ambiguity resolution** — when the regex extractor returns nothing *or* a partial result (missing merchant/date), Granite fills the gaps; regex fields always win (`classification_source` = `regex`, `granite`, or `regex+granite`).
- **Broader extractor coverage** — wallet-style patterns ("spent ₹X at Zomato", "paid to Swiggy via UPI") added alongside bank alerts.

### Phase 2

- **Gmail OAuth connect** — Profile → Synced Emails → "Connect with Google" (`GET /api/gmail/connect` → Google consent → `/api/gmail/callback`). Tokens are Fernet-encrypted in `oauth_connections`; multiple Gmail accounts per user supported.
- **Email pipeline** (`app/services/email_pipeline.py`) — discovery queries → deterministic classifier → regex extractor (Indian bank/wallet formats) → Granite fallback via Ollama → validation/dedupe → `transactions` storage. Message bodies are processed in memory only and never persisted; processed ids are tracked in `processed_emails`.
- **Sync** — `POST /api/gmail/accounts/{id}/sync` runs historical sync via Celery (Redis broker) with FastAPI BackgroundTasks fallback; progress streams to the browser over SSE (`gmail_sync_progress` events). `POST /api/gmail/push` accepts Gmail Pub/Sub notifications for incremental syncs; `POST /api/gmail/accounts/{id}/watch` registers a watch when `GMAIL_PUBSUB_TOPIC` is set.
- Frontend: connect button, per-account Sync now, live "Syncing x/y" chips on Profile.

Phase 1 recap: auth (email/password + Google OAuth), transactions sort/filter/pagination, category correction (1-edit rule), accounts & payment apps, income, budgets/rollover, savings goal, bills/subscriptions, SSE profile stream. Bills appear inside today's transactions; synced emails carry Verified/Pending/Failed tags; no CSV anywhere.

## Setup

```bash
cd backend
python -m venv .venv && .venv\Scripts\activate   # Windows
pip install -r requirements.txt
cp .env.example .env                              # fill in values
```

### Database

MySQL is the target. Create the database and user, put the URL in `backend/.env`:

```
DATABASE_URL=mysql+pymysql://rupeepulse:SECRET@localhost:3306/rupeepulse?charset=utf8mb4
```

For local dev without MySQL, SQLite works for a smoke test:

```bash
set DATABASE_URL=sqlite:///./dev.db   # PowerShell: $env:DATABASE_URL="sqlite:///./dev.db"
python -c "from app.database.connection import engine,Base; from app.database import models; Base.metadata.create_all(engine)"
```

### Run

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 — the frontend is served by FastAPI (or open `frontend/login.html` directly; CORS is open for dev).

### Migrations

```bash
cd backend
alembic upgrade head        # applies migrations/versions/158c95e71975_initial_schema.py
alembic revision --autogenerate -m "describe change"   # after model changes
```

The initial migration was generated against SQLite; regenerate against MySQL before production use if types differ.

### Phase 2 services (optional but recommended)

```bash
# Redis — Celery broker + SSE event fan-out
# Windows: Memurai or `docker run -p 6379:6379 redis`

# Celery worker (from backend/, with .env loaded)
celery -A app.workers.celery_app worker -l info

# Ollama + Granite (LLM fallback extractor)
ollama pull granite4.2:3b   # model name configurable via GRANITE_MODEL
```

Without Redis, sync falls back to FastAPI BackgroundTasks (progress SSE still works only if Redis is up; otherwise sync runs silently). Without Ollama, only the deterministic regex extractor is used.

### Tests

```bash
cd backend
pytest tests -q
```

## Roadmap

- **Phase 4:** Live SSE dashboard updates, odometer animations, profile status states.
- **Phase 5–8:** Financial management depth, budget engine, agentic AI advisory + what-if, production hardening.
