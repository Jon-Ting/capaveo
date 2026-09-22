# Structure

Monorepo with backend and frontend side by side at the repo root.

```
/
├── docker-compose.yml        # Postgres + backend + frontend
├── README.md
├── .kiro/steering/           # product.md, tech.md, structure.md
├── backend/
│   ├── pyproject.toml        # uv-managed
│   ├── uv.lock
│   ├── alembic.ini
│   ├── migrations/           # Alembic versions
│   ├── app/
│   │   ├── main.py           # FastAPI app + router wiring
│   │   ├── config.py         # settings from env
│   │   ├── db.py             # engine, session
│   │   ├── models/           # SQLAlchemy 2.0 models
│   │   ├── schemas/          # Pydantic v2 schemas
│   │   ├── routers/          # thin route handlers (auth, events, tags, aggregates, export)
│   │   ├── services/         # business logic (recurrence, aggregation, csv)
│   │   └── auth/             # jwt, hashing, get_current_user
│   └── tests/                # test_*.py (pytest + httpx)
└── frontend/
    ├── package.json
    ├── next.config.js        # output: 'export'
    ├── app/                  # App Router routes (login, register, calendar dashboard)
    ├── components/           # calendar, event modal, heatmap, charts
    ├── lib/                  # api client (TanStack Query), auth helpers
    └── __tests__/            # Vitest + RTL
```

## Naming
- Python: snake_case modules/functions, PascalCase classes.
- TS/React: PascalCase components, camelCase functions/vars, kebab-case route segments.
- Keep model files one concept each under `models/`.
