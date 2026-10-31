# Tech

## Backend
- Python, **FastAPI**, managed with **uv** (`uv sync`, `uv run <command>` — never call
  python/pytest/ruff directly).
- **SQLAlchemy 2.0** (typed, modern style) + **Alembic** migrations.
- **Pydantic v2** for schemas.
- **Postgres**.
- **python-dateutil** for RFC 5545 RRULE expansion. EXDATE cancels a single occurrence.
  Actuals are logged per occurrence (`occurrence_actuals`); per-occurrence field overrides
  are out of scope (V2).
- Auth: OAuth2 password flow + JWT via **PyJWT**, password hashing via
  **passlib[bcrypt]**. A `get_current_user` dependency; every data query scoped to the
  current user. Store JWT in an httpOnly cookie where practical.
- Tests: **pytest** + **httpx**.

## Frontend
- **Next.js (App Router) + TypeScript**, run as a **statically-exported SPA**
  (`output: 'export'`). FastAPI stays the only server — no Node SSR runtime.
- **FullCalendar** (dayGrid / timeGrid / multiMonth + rrule plugin), loaded via **dynamic
  import with `ssr: false`** (it is client-only).
- **TanStack Query** for data fetching against FastAPI.
- **Recharts** for totals/breakdown panels.
- Tests: **Vitest** + **React Testing Library**.

## Infra
- **Docker Compose** for local dev (Postgres + backend + frontend). One `docker compose up`
  must run everything. Managed hosting chosen later.

## Conventions
- Pin exact versions; commit `uv.lock`.
- Type hints on all new Python functions/methods (built-in generics `list[str]`, `X | None`).
- One-liner docstrings.
- `logging` with a module-level `logger = logging.getLogger(__name__)`; never `print()`.
- **ruff** for lint + format (`uv run ruff format .`, `uv run ruff check .`).
- Keep route handlers thin; business logic lives in utility/service modules.
- Tests live in `tests/`, named `test_*.py`.

## Security defaults
- Validate/sanitize all external input; parameterized queries only (SQLAlchemy handles this
  — never string-interpolate SQL).
- Never commit secrets; use env vars, reference by key name. Flag `.env`, `*.pem`, `*.key`.
- Pin dependency versions; prefer well-known maintained packages.

## Process
- Test-driven, incremental. Write tests as part of each task, not after. Every task ends in
  a working, demoable increment wired into the app — no orphaned code.
