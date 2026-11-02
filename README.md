# Capaveo

A personal capacity-forecasting and load-budgeting tool that uses a calendar as its
interface. It is not a general-purpose calendar — the calendar is the UI, the product is the
forecast. It lets you see how much **time, energy, and money** an upcoming stretch
(day / week / month / year) will demand *before* it arrives, so you can adjust and avoid
burning out.

## Features

- **Auth & isolation** — email/password sign-in; all data is private to your account.
- **Events** — create/edit/delete events with estimated **energy** and **money** costs;
  **time** is derived from duration. All-day and multi-day events supported.
- **Recurrence** — daily/weekly/monthly/yearly via RFC 5545 RRULE, with single-occurrence
  cancellation; recurring series are logged and edited per occurrence.
- **Time zones** — the app stores an IANA time zone on your account (prefilled from the
  browser, editable under Settings). Days, weeks, months, budgets and the forecast are all
  computed in your local zone, DST included.
- **Resource load** — bar chart of per-period totals for a chosen resource, color-coded by
  intensity (energy uses a diverging restorative-vs-draining scale), scaled within the view.
  Draining and restorative energy are shown alongside the net figure. A **rolling average**
  line smooths the trend across periods.
- **Budgets** — set per-resource day/week/month limits (optionally per tag); over-budget
  periods are marked on the calendar and in the load view. Edit limits inline.
- **Forecast** — a forward-looking summary of the upcoming periods against your recent
  baseline, so you can see a heavy stretch before it arrives.
- **Tags** — flat tags (optionally a `people` kind) with a colour and optional **default
  energy/money costs** applied to new and synced events. Rename and recolour in place.
- **Load by tag / people** — see how much each tag or people-category costs you across
  time, energy and money — the proxy for "which people-category drains me".
- **Actuals & calibration** — optionally log actual costs per occurrence and track
  estimated-vs-actual variance; the calibration panel surfaces how far your estimates run.
- **Sustainable level** — set a sustainable weekly energy level, used as the reference when
  no budget applies.
- **Google Calendar sync** — connect a Google account and pull events in (inbound-only by
  default; see below).
- **CSV import / export** — export all events, costs and tags; import events from CSV.

Energy is estimated on a signed −5…+5 scale per event (restorative events are negative);
money is non-negative.

## Tech stack

- **Backend**: FastAPI, SQLAlchemy 2.0, Alembic, Postgres, python-dateutil (RRULE), PyJWT +
  bcrypt. Managed with `uv`. Tests: pytest + httpx.
- **Frontend**: Next.js (App Router) as a statically-exported SPA, TanStack Query,
  FullCalendar (+ rrule plugin), Recharts. Tests: Vitest + React Testing Library.
- **Infra**: Docker Compose (Postgres + backend + frontend).

## Run it

Requires Docker and Docker Compose.

```bash
cp .env.example .env   # then set a real JWT_SECRET; adjust DB_HOST_PORT if 5433 is taken
docker compose up --build
```

- Frontend: http://localhost:3000
- Backend API + Swagger docs: http://localhost:8000/docs

A single `docker compose up` runs everything: Postgres, the backend (which applies database
migrations on startup, then serves the API) and the frontend. Register an account from the UI
to get started.

The dashboard is split into three pages:

- **Calendar** — month/week/day/year views, colour-coded by resource intensity.
- **Insights** — load chart, forecast, budgets, and the tag, people and calibration panels.
- **Settings** — time zone, sustainable energy level, tags, Google connection and CSV
  import/export.

## Connect Google Calendar (optional)

Calendar sync is off until you set up a Google OAuth client. Without one, the dashboard
hides the "Connect Google Calendar" button. To enable it:

1. In the [Google Cloud console](https://console.cloud.google.com/), create (or pick) a
   project and enable the **Google Calendar API**.
2. Configure the **OAuth consent screen** (External is fine for personal use) and add your
   own Google account as a test user while the app is unverified.
3. Create an **OAuth client ID** of type **Web application**. Under *Authorized redirect
   URIs* add the backend callback — for local dev:
   `http://localhost:8000/sync/google/callback`.
4. Copy the client ID and secret into `.env`:

   ```bash
   GOOGLE_CLIENT_ID=<your client id>
   GOOGLE_CLIENT_SECRET=<your client secret>
   GOOGLE_REDIRECT_URI=http://localhost:8000/sync/google/callback
   FRONTEND_URL=http://localhost:3000   # where the callback sends the browser back
   ```

   Also set `SYNC_TOKEN_ENCRYPTION_KEY` (a Fernet key — see `.env.example` for how to
   generate one). It's required outside dev, where refresh tokens are encrypted at rest.

5. Restart the backend. "Connect Google Calendar" now appears under **Calendar sync** on the
   dashboard. After you grant consent, Google returns you to the dashboard with a success or
   error message.

Notes:

- Sync **pulls from Google only** by default. Outbound push (`SYNC_OUTBOUND_ENABLED`) stays
  off until the sync-safety work lands, because a push can overwrite Google fields Capaveo
  doesn't manage.
- For a deployed instance, use HTTPS URLs and register the production redirect URI
  (`https://<your-host>/sync/google/callback`) and `FRONTEND_URL` accordingly.
- Never commit real client credentials. They live only in `.env` / your host's secret store.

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
npm run test      # Vitest
npm run lint      # ESLint
npx tsc --noEmit  # type check
npm run build     # static export to out/
npm run dev       # dev server on :3000 (run manually)
```

Many date-sensitive bugs only surface outside UTC, so run the date-sensitive tests under a
second zone too, e.g. `TZ=Australia/Sydney npm run test`.

### CI and smoke checks

GitHub Actions (`.github/workflows/ci.yml`) runs backend (pytest + ruff) and frontend
(vitest + `tsc --noEmit` + build) on every push and PR, with the test suites run under both
`TZ=UTC` and `TZ=Australia/Sydney`. For a manual pass before shipping, follow
[`docs/browser-smoke.md`](docs/browser-smoke.md).

## Security notes

- Secrets come from environment variables; never commit `.env`. `JWT_SECRET` must be a long
  random string in any real deployment.
- The auth cookie is `httpOnly`; set `secure=True` (HTTPS) before deploying.
- All event/tag queries are scoped to the authenticated user.

## Deferred to later versions

Background/scheduled sync, workers and webhooks; outbound push to Google (off by default
until the sync-safety work is finished); Microsoft/Apple sync providers; per-field conflict
merge; holiday calendars; per-occurrence recurrence field overrides; sharing/teams; xlsx
export.
