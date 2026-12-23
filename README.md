# RupeePulse

AI-powered personal financial intelligence platform — Indian Rupee (INR) focused.
Understand your money. Predict your spending. Control your financial future.

**Stack:** FastAPI + SQLAlchemy + MySQL · vanilla HTML/CSS/JS frontend · Granite 4.2:3B via Ollama (later phases) · Gmail API (later phases).

## Status — Phase 1

- FastAPI backend: auth (email/password dev + Google OAuth endpoints), transactions (sort/filter/pagination), category correction (1-edit rule), accounts & payment apps, income, budgets/rollover, savings goal, bills/subscriptions, Gmail account records + verify, SSE profile stream.
- Frontend: 5 screens matching the Stitch "jungle" design — login (hybrid auth), dashboard, savings schedule, transactions & rollover (full sortable payment history), profile/wallets/bills.
- Bills appear inside today's transactions with category editing; synced emails carry Verified/Pending/Failed tags; CSV import does not exist anywhere.
- Gmail sync, Celery workers, and Granite agents are Phase 2+ — endpoints return honest `not configured` states rather than fake data.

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

### Tests

```bash
cd backend
pytest tests -q
```

## Roadmap

- **Phase 2:** Gmail OAuth + Gmail API ingestion, multiple accounts, historical sync, Gmail Watch/Pub/Sub, Celery workers, Redis events.
- **Phase 3:** Transaction extraction pipeline, Granite ambiguity resolution, dedup/validation.
- **Phase 4:** Live SSE dashboard updates, odometer animations, profile status states.
- **Phase 5–8:** Financial management depth, budget engine, agentic AI advisory + what-if, production hardening.
