# Capaveo

A personal capacity-forecasting and load-budgeting tool that uses a calendar as its
interface. It is not a general-purpose calendar — the calendar is the UI, the product is the
forecast. It lets you see how much **time, energy, and money** an upcoming stretch
(day / week / month / year) will demand *before* it arrives, so you can adjust and avoid
burning out.

## Features (V1)

- Email/password auth with per-user data isolation (all data is private to your account).
- Create/edit/delete events with estimated **energy** and **money** costs; **time** is derived
  from event duration.
- Recurring events (daily/weekly/monthly/yearly) via RFC 5545 RRULE, with single-occurrence
  cancellation.
- **Resource load** view: bar chart of per-period totals for a chosen resource, color-coded by
  intensity (energy uses a diverging scale — restorative vs. draining), scaled within the view.
- **Load by tag**: tag events (including a `people` kind) and see how much each category costs
  you — the proxy for "which people-category drains me".
- Optional, user-initiated **actuals** logging with estimated-vs-actual variance.
- **CSV export** of all events, costs, and tags.

## Tech stack

- **Backend**: FastAPI, SQLAlchemy 2.0, Alembic, Postgres, python-dateutil, PyJWT + bcrypt.
  Managed with `uv`.
- **Frontend**: Next.js (App Router) as a statically-exported SPA, TanStack Query,
  FullCalendar, Recharts.
- **Infra**: Docker Compose.

## Run it

Requires Docker and Docker Compose.

```bash
cp .env.example .env   # then set a real JWT_SECRET; adjust DB_HOST_PORT if 5433 is taken
docker compose up --build
```

- Frontend: http://localhost:3000
- Backend API + Swagger docs: http://localhost:8000/docs

The backend applies database migrations automatically on startup, then serves the API.
Register an account from the UI to get started.

## Development

### Backend

```bash
cd backend
uv sync
docker compose up -d db          # Postgres for tests/local runs
uv run alembic upgrade head      # apply migrations (uses DATABASE_URL)
uv run pytest                    # run tests
uv run ruff check . && uv run ruff format .
```

Tests use a dedicated `app_test` database and default to `localhost:5434`
(override with `TEST_DATABASE_URL`).

### Frontend

```bash
cd frontend
npm install
npm test          # Vitest
npm run build     # static export to out/
npm run dev       # dev server on :3000 (run manually)
```

## Security notes

- Secrets come from environment variables; never commit `.env`. `JWT_SECRET` must be a long
  random string in any real deployment.
- The auth cookie is `httpOnly`; set `secure=True` (HTTPS) before deploying.
- All event/tag queries are scoped to the authenticated user.

## Deferred to later versions

Cumulative/rolling load across periods, hard budgets and overload alerts, calendar
import/sync, holiday calendars, CSV import, per-occurrence recurrence edits, sharing/teams.
