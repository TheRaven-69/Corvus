# Corvus

Corvus is a workout planning and tracking application for people who want a
structured alternative to notes and spreadsheets. The backend supports the
personal workout flow from account registration to exercise selection, reusable
templates, workout recording, session history, and post-workout muscle summaries.

## Current implementation

| Capability | Backend | Frontend on this branch |
| --- | --- | --- |
| Account registration, login, refresh sessions, logout | Complete | Existing UI |
| Exercise catalog with personal exercise creation, editing, copying, and archiving | Complete | Catalog UI requires API integration |
| 12 muscle groups, 38 regions, and primary/secondary exercise targets | Complete | Integration pending |
| Private templates with ordered exercises, sets, reps, weight, and notes | Complete | Existing builder requires updated exercise types |
| Start, edit, record, complete, and cancel workout sessions | Complete | Integration pending |
| Workout history and completed-session duration statistics | Complete | Integration pending |
| Historical exercise snapshots and completed-workout muscle summaries | Complete | Muscle visualization pending |

The exercise catalog contains 16 seeded system exercises. Personal exercise
edits preserve exercise identity; archiving preserves existing templates and
workout history. Sessions store snapshots of exercise names, muscle targets,
roles, and hierarchy metadata.

The muscle-summary endpoint counts completed working sets for each muscle group
and region, with separate primary and secondary participation. This provides
the data for the future interactive muscle map.

The `feature/exercise-muscle-groups` branch contains the completed backend
implementation. Its existing React client has authentication, responsive
English/Ukrainian navigation, an exercise catalog, and a template builder. The
client uses the previous exercise API fields and requires integration with the
new `muscle_targets` contract before the exercise and template flows can be used
with this backend. Workout recording and muscle-map UI integration are the next
milestone on the frontend branch.

## Technology and structure

- Backend: Python 3.13, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL, Pytest.
- Frontend: React, TypeScript, Vite, i18next, Phosphor Icons, plain CSS.
- Checks: Ruff for backend; Vitest/Testing Library, Oxlint, and TypeScript for frontend.
- Development: Docker Compose for PostgreSQL/API; Vite for frontend.
- GitHub Actions: separate backend and frontend quality workflows.

```text
Corvus/
├── backend/              FastAPI, migrations, tests, compose.yaml
├── frontend/             React client, styles, and behavior tests
├── .github/workflows/    backend and frontend CI
└── README.md
```

Detailed guides: [backend README](backend/README.md),
[frontend README](frontend/README.md), and [API contract](backend/API.md).
Local `PRODUCT.md` and `DESIGN.md`, when present, are planning/design notes and
are not required to run the application.

## Quick start

Install Docker with Compose and Node.js 24 (the version used by frontend CI).
The commands below use Bash, including Git Bash on Windows.

### Backend

From the repository root, create configuration only if it does not exist:

```bash
test -f backend/.env || cp backend/.env.example backend/.env
```

Set `POSTGRES_PASSWORD` and `CORVUS_JWT_SECRET_KEY` in `backend/.env`. For local
HTTP development use `CORVUS_DEBUG=true`. Then:

```bash
cd backend
docker compose up --build
```

Compose starts PostgreSQL, applies Alembic migrations, and starts the API.
Default endpoints are [API health](http://localhost:8000/health) and
[interactive API documentation](http://localhost:8000/docs). Routes have no
`/api` prefix. Compose is located in `backend/`, not at the repository root.

### Frontend

In a second terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite, normally `http://localhost:5173`.
The frontend API default is `http://localhost:8000`; customize
`VITE_API_BASE_URL` in `frontend/.env.local` when needed. Allow the actual
frontend origin in backend `CORVUS_CORS_ORIGINS`, and use matching local
hostnames for cookie authentication. Restart Vite after changing its environment.

Use the interactive API documentation to exercise the complete backend flow
while the frontend integration is pending.

Do not commit `.env` files or use example secrets in production. Refresh cookies
are HttpOnly and become Secure when backend debug is false; production requires
HTTPS. The development Compose configuration is not a production deployment guide.

## Checks

Backend, from `backend/` with its Python environment and development dependencies
installed (see its README):

```bash
python scripts/run_unit_tests.py
python -m ruff check .
python -m ruff format --check .
```

Run the full backend suite with Docker running and the `postgres:18` image
available locally:

```bash
CORVUS_DATABASE_URL='sqlite+aiosqlite:///:memory:' \
  CORVUS_RUN_POSTGRES_MIGRATION_TESTS=1 pytest -q
```

PostgreSQL migration and concurrency tests run against disposable containers.
The ordinary unit tests use SQLite. The expected full-suite result for the
completed backend feature is 939 passing tests.

Check the version and ORM consistency of an initialized local database:

```bash
alembic current
alembic check
```

The exercise feature migration head is `db1bc1eed9ac`.

Frontend, from `frontend/`:

```bash
npm test
npm run lint
npm run build
```

CI runs the backend unit suite and quality checks, along with frontend tests,
lint, and build. Backend coverage includes API behavior, ownership, persistence,
historical data integrity, migration tests, and concurrent writes. Frontend
tests cover rendered behavior with mocked HTTP responses, including template
editing and keyboard interactions. End-to-end verification with the updated
backend belongs to frontend integration.

## Scope

Complete the personal workout flow across the backend and frontend before
adding platform features. Historical sessions remain stable when their source
templates or exercises change. Per-exercise progress visualization, coach roles,
nutrition, AI recommendations, and gym management remain future product work.
