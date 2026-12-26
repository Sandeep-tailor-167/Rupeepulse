# RupeePulse — Setup

Personal AI-powered financial intelligence app (Indian market). Phases 1–4 implemented:
foundation, Gmail sync, transaction intelligence, live dashboard.

## Stack

- **Backend:** Python + FastAPI + SQLAlchemy (MySQL `RupeePluse02`)
- **LLM:** Ollama `llama3.2:latest` (auto-started by the backend)
- **Auth:** Firebase Auth "Continue with Google" → backend session JWT
- **Gmail:** Google OAuth2 (gmail.metadata + gmail.readonly), Testing mode → beta test users only
- **Frontend:** vanilla HTML/CSS/JS, Stitch "jungle" design, same origin as API

## Run it

```bash
cd backend
pip install -r requirements.txt
# create DB once:
#   mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS RupeePluse02 CHARACTER SET utf8mb4"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000 → redirects to `login.html`.

Tables are auto-created on startup (`Base.metadata.create_all`) and categories seeded.

## Required configuration (`backend/.env`)

Already filled for local dev. Key items:

| Var | Purpose |
|---|---|
| `DB_*` | MySQL connection (`RupeePluse02`) |
| `FIREBASE_PROJECT_ID` | `rupeepluse0002` — verifies Firebase ID tokens |
| `JWT_SECRET` | session token secret |
| `GOOGLE_CLIENT_SECRET_PATH` | `client_secret_gmail.json` (Gmail OAuth client, redirect `http://localhost:8000/api/gmail/callback`) |
| `GMAIL_REDIRECT_URI` | must match the OAuth client's authorized redirect URI |
| `OLLAMA_MODEL` | `llama3.2:latest` |
| `OLLAMA_AUTOSTART` | backend spawns `ollama serve` if not running |

## Firebase web config

`frontend/assets/js/firebase-config.js` is already filled with the
`rupeepluse0002` web app config. The Firebase project (`rupeepluse0002`) is
separate from the Gmail Google Cloud project (`rupeepulse-518605`) — login is
public for everyone; Gmail connect stays beta/test-users-only.

## Gmail beta flow

1. Firebase login works for everyone.
2. "Connect Gmail (beta)" shows only for users with `is_beta_tester = 1` in the `users` table
   (Gmail OAuth consent screen is in Testing mode → only listed test users can authorize).
3. OAuth callback stores the refresh token AES-256-GCM-encrypted in `gmail_accounts`.
4. First scan covers ~8 months (`HISTORY_MONTHS`); afterwards it resumes from
   `last_scan_at`. Progress streams over SSE (`/api/sync/stream`) to the dashboard bar.

To make a user a beta tester:

```sql
UPDATE users SET is_beta_tester = 1 WHERE email = 'you@gmail.com';
```

## Email pipeline

1. **Gmail query** — keyword-filtered `messages.list` (`debited|credited|₹|Rs.|UPI…`).
2. **Classifier** — sender-domain allowlist + amount/action regex + blocklist.
3. **Extractor** — deterministic templates first (bank/UPI/FamApp formats), Ollama
   `llama3.2` JSON fallback for ambiguous mails.
4. **Validator** — requires amount + date + direction; dedupes by `tx_ref`/message id;
   incomplete candidates are never stored.

Emails that pass filters but contain no payment are recorded as `no_payment`
("No payment detected on this mail" counts appear in Profile → scan stats).

## Data rules (per product spec)

- CSV/Excel import and manual add are **always enabled** — nothing is disabled
  after Gmail verification. Duplicates and incomplete rows are skipped.
- Category can be changed **any number of times** on any transaction.
- Verified badge = extracted & validated (Gmail/CSV/manual all verified on save).
- No original email bodies are stored — only extracted fields + message id.

## API overview

```
POST /api/auth/firebase          Firebase ID token → session JWT
GET  /api/auth/me
GET  /api/gmail/auth-url         (beta only) → Google consent URL
GET  /api/gmail/callback         OAuth redirect
GET  /api/gmail/accounts
POST /api/gmail/accounts/{id}/scan
DELETE /api/gmail/accounts/{id}
GET  /api/transactions           filters: q, category, direction, source, verified, is_bill,
                                 date_from/to, sort_by(date|amount|category|merchant|source), sort_dir
POST /api/transactions           manual add
PATCH /api/transactions/{id}     category/merchant/note/is_bill
DELETE /api/transactions/{id}
POST /api/transactions/import    .csv/.xlsx upload
GET  /api/transactions/categories
GET  /api/profile/summary
GET  /api/sync/stream?token=JWT  SSE (snapshot + sync events)
GET  /api/accounts               banks/wallets + payment apps + total_known_funds
POST/PATCH/DELETE /api/accounts|payment-apps|income|bills|planned-expenses
POST /api/bills/detect           recurring-payment detection from history
GET  /api/budgets/summary        per-category budget vs spend
GET  /api/goals/summary          savings-goal progress + on-track check
POST /api/chat                   advisor chatbot (Ollama)
POST /api/gmail/accounts/{id}/watch   Gmail push watch → Pub/Sub
POST /api/gmail/webhook?token=…       Pub/Sub push receiver (see above)
GET  /api/health
```

## Production deployment (Docker)

```bash
docker compose up -d --build        # app + MySQL + Redis + Celery worker + beat
# optional self-hosted Ollama (~4GB+ image):
docker compose --profile llm up -d ollama
```

- `app` serves API + frontend on :8000; `worker`/`beat` run Gmail scans via Celery.
- Set `USE_CELERY=true` and `REDIS_URL=redis://redis:6379/0` (already in compose).
- `OLLAMA_HOST` defaults to `host.docker.internal:11434` — install Ollama on the
  host, or enable the `llm` compose profile and set `OLLAMA_HOST=http://ollama:11434`.
- Secrets live in `backend/.env` (mounted via `env_file`); never commit it.

### Gmail Watch → Pub/Sub (real-time sync, optional)

1. GCP Console → Pub/Sub → create topic `gmail-notifications` and a **push
   subscription** to `https://<your-host>/api/gmail/webhook?token=<GMAIL_WEBHOOK_TOKEN>`.
2. Grant `gmail-api-push@system.gserviceaccount.com` **Pub/Sub Publisher** on the topic.
3. Set in `.env`: `GMAIL_PUBSUB_TOPIC=projects/<proj>/topics/gmail-notifications`
   and a random `GMAIL_WEBHOOK_TOKEN`.
4. Per connected account call `POST /api/gmail/accounts/{id}/watch` (or add a UI
   button later) — Gmail then pushes new-mail notifications; each push triggers
   an incremental scan. Watches expire (~7 days); re-call `/watch` to renew.
   Fallback: Celery beat polls every `SYNC_POLL_INTERVAL_SECONDS` regardless.

## Celery / Redis (optional, for multi-process)

```bash
# local dev without Docker:
redis-server
celery -A app.workers.celery_app worker -l info     # terminal 1
celery -A app.workers.celery_app beat -l info       # terminal 2
```

Set `REDIS_URL=redis://localhost:6379/0` and `USE_CELERY=true` in `backend/.env`.
Redis also carries SSE events across processes, so scan progress still reaches
the dashboard when scans run in the worker.

## Alembic migrations

`create_all` still handles dev. For prod changes:

```bash
cd backend
alembic revision --autogenerate -m "describe change"
alembic upgrade head
```

The current schema was baselined with `alembic stamp head`.
