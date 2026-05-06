# eSusu Backend

FastAPI backend for the eSusu platform, a trust-first rotating savings product for community savings circles. This service owns authentication, group lifecycle, invites, contributions, payouts, disputes, notifications, profile management, and integrations with Supabase, messaging channels, and planned blockchain/payment rails.

## What this service does

- Exposes the API under `/api/v1`
- Manages user registration, login, OTP flows, Google OAuth profile completion, and HttpOnly cookie sessions
- Stores application data in PostgreSQL via Supabase
- Handles groups, member invites, member approval, payout methods, disputes, notifications, swaps, and emergency fund workflows
- Verifies Supabase JWTs locally for authenticated routes
- Provides the backend foundation for planned Kotani Pay, Smile Identity, WhatsApp, Telegram, and Celo integrations

## Current stack

- FastAPI
- asyncpg
- Supabase Auth and Storage
- PostgreSQL
- Celery + Redis
- httpx
- Web3.py
- pytest / pytest-asyncio

## Project structure

```text
backend/
├── app/
│   ├── api/v1/routes/       # FastAPI route handlers
│   ├── core/                # settings, auth deps, token verification, rate limiter
│   ├── db/                  # asyncpg pool management
│   ├── integrations/        # external provider clients
│   ├── schemas/             # request/response models
│   ├── services/            # business logic
│   ├── tasks/               # Celery jobs and listeners
│   └── main.py              # FastAPI app entrypoint
├── supabase/migrations/     # versioned SQL migrations
├── requirements.txt
├── .env.example
└── back_project.md          # detailed product/backend blueprint
```

## Main modules

- `auth`: register, login, OTP, session cookie flow, Google OAuth profile completion
- `groups`: create groups, update settings, list groups, group details, member listing, invite generation
- `invites`: invite acceptance, approval, pending member review
- `users`: public profile, payout method linking, profile updates
- `contributions`: contribution-related operations
- `payouts`: payout-related operations
- `swaps`: payout position swap flows
- `disputes`: dispute creation and retrieval
- `notifications`: notification fetch and read status
- `emergency_fund`: emergency fund request and voting flows

## Environment variables

Copy `.env.example` to `.env` and fill the required values.

Important values:

- `APP_ENV`
- `DATABASE_URL`
- `DATABASE_DIRECT_URL`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_KEY`
- `SUPABASE_ANON_KEY`
- `SUPABASE_JWT_SECRET`
- `ARKESEL_API_KEY`
- `ARKESEL_SENDER_ID`

Notes:

- The API runtime uses `DATABASE_URL`.
- `DATABASE_DIRECT_URL` is intended for migrations and admin tooling.
- For Supabase, `DATABASE_URL` should normally be the pooled connection string on port `6543`.
- `DATABASE_DIRECT_URL` should normally be the direct Postgres host on port `5432`.
- Do not point `pooler.supabase.com` at port `5432`. That combination is a common misconfiguration and will often hang during the Postgres handshake instead of failing cleanly.

## Local setup

1. Create and activate a virtual environment.
2. Install dependencies.
3. Create `backend/.env`.
4. Start the API.

```bash
cd backend
python -m venv env
source env/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Health check:

```bash
curl http://127.0.0.1:8000/health
```

## Auth model

- Email/password login is handled through Supabase Auth.
- Access tokens are stored in an HttpOnly `access_token` cookie.
- Authenticated routes read the cookie first, then fall back to a bearer token if present.
- Supabase JWTs are verified locally in `app/core/security.py` to avoid a live Supabase round-trip for every request.

## Database and migrations

- Data access is currently built on `asyncpg`, not SQLAlchemy ORM.
- The connection pool is created lazily on first request and closed on shutdown.
- SQL migrations live in `backend/supabase/migrations/`.

Apply the local helper migration script:

```bash
cd backend
source env/bin/activate
python apply_migration.py
```

## Background jobs

Celery and Redis are included for scheduled and async work such as:

- contribution reminders
- notification delivery
- round processing
- blockchain event handling

Relevant modules:

- `app/tasks/celery_app.py`
- `app/tasks/notification_tasks.py`
- `app/tasks/contribution_tasks.py`
- `app/tasks/round_tasks.py`
- `app/tasks/blockchain_listener.py`

## Known local development caveat

This backend depends on successful Postgres-over-TLS connectivity to the configured Supabase endpoint. If registration or any DB-backed route hangs or times out, verify the database connection outside the app first:

```bash
psql "postgresql://...@<supabase-host>:6543/postgres?sslmode=require&connect_timeout=10"
```

If `psql` itself times out, the issue is not FastAPI route logic. It is the network path, DNS, TLS negotiation, or the chosen Postgres endpoint.

## API entrypoint

- App file: [app/main.py](/home/dae/Main/PERSONAL_PROJECTS/esusu/backend/app/main.py)
- Base URL: `http://127.0.0.1:8000/api/v1`

## Status

This backend is partially implemented. The route surface and service layout are in place, but several planned capabilities in `back_project.md` are still scaffold-level or integration-pending, especially around KYC, blockchain settlement, payment rails, and background automation.
