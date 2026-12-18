# Corvus backend

The Corvus backend is a FastAPI service responsible for authentication,
authorization, persistence, and workout-domain business rules.

The API implements registration, access/refresh-token authentication, an exercise
catalog with hierarchical muscle groups, private workout templates, workout
sessions, history, duration statistics, and completed-workout muscle summaries.

See [API.md](API.md) for request examples, validation, PATCH semantics, and errors.

## Available endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service health check |
| `POST` | `/auth/register` | Create a user account |
| `POST` | `/auth/login` | Sign in and create a refresh session |
| `POST` | `/auth/refresh` | Rotate the refresh session and issue an access token |
| `GET` | `/auth/me` | Return the authenticated user |
| `POST` | `/auth/logout` | Revoke the current refresh session |
| `GET` | `/muscle-groups` | Read the muscle-group catalog |
| `GET` | `/exercises` | List active system and own exercises |
| `POST` | `/exercises` | Create a personal exercise |
| `PATCH` | `/exercises/{exercise_id}` | Update an owned active exercise |
| `POST` | `/exercises/{exercise_id}/copy` | Copy a system exercise |
| `DELETE` | `/exercises/{exercise_id}` | Archive an owned exercise |
| `GET` | `/workout-templates` | List own templates |
| `POST` | `/workout-templates` | Create a template with exercises and sets |
| `GET` | `/workout-templates/{template_id}` | Read an owned template |
| `PATCH` | `/workout-templates/{template_id}` | Update an owned template |
| `DELETE` | `/workout-templates/{template_id}` | Delete an owned template |
| `POST` | `/workout-sessions` | Start a session from a template |
| `GET` | `/workout-sessions` | List paginated workout history |
| `GET` | `/workout-sessions/active` | Read the active workout |
| `GET` | `/workout-sessions/stats` | Read completed-workout duration statistics |
| `GET` | `/workout-sessions/{session_id}` | Read an owned session |
| `PATCH` | `/workout-sessions/{session_id}` | Update workout notes |
| `PATCH` | `/workout-sessions/{session_id}/sets/{set_id}` | Record or edit a set |
| `DELETE` | `/workout-sessions/{session_id}/sets/{set_id}` | Delete an eligible set |
| `POST` | `/workout-sessions/{session_id}/exercises` | Add a catalog exercise |
| `PATCH` | `/workout-sessions/{session_id}/exercises/{exercise_id}` | Update exercise notes |
| `DELETE` | `/workout-sessions/{session_id}/exercises/{exercise_id}` | Delete an eligible exercise |
| `POST` | `/workout-sessions/{session_id}/exercises/{exercise_id}/sets` | Add a set |
| `POST` | `/workout-sessions/{session_id}/exercises/{exercise_id}/replace` | Replace an eligible exercise |
| `POST` | `/workout-sessions/{session_id}/exercises/reorder` | Reorder session exercises |
| `POST` | `/workout-sessions/{session_id}/complete` | Complete a workout |
| `POST` | `/workout-sessions/{session_id}/cancel` | Cancel a workout |
| `GET` | `/workout-sessions/{session_id}/muscle-summary` | Count completed working sets by muscle group and role |

OpenAPI documentation is available at `/docs` while the application is
running; the generated schema is at `/openapi.json`. There is no `/api` prefix.
All exercise, muscle-group, template, and workout-session routes require a Bearer access token.

## Structure

```text
backend/
├── app/
│   ├── api/             routers and request dependencies
│   ├── core/            configuration and security
│   ├── db/              SQLAlchemy models and sessions
│   ├── repositories/    persistence operations
│   ├── schemas/         Pydantic request and response models
│   ├── services/        business logic
│   └── main.py          FastAPI application
├── migrations/          Alembic migrations
├── scripts/             development helper scripts
└── tests/               API, service, schema, and database tests
```

`app/api/router.py` collects the auth, exercise, template, and workout-session routers.
`main.py` includes that router and defines `/health`. Services coordinate
transactions; repositories perform database queries and flush changes.

## Run with Docker Compose (Git Bash)

Run commands from `backend/`, where `compose.yaml` lives. For a new environment,
copy the example configuration; do not overwrite an existing `.env`:

```bash
cp .env.example .env
```

Set secure values for `POSTGRES_PASSWORD` and `CORVUS_JWT_SECRET_KEY`, then run:

```bash
docker compose up --build
```

Compose starts PostgreSQL, applies all Alembic migrations, and serves the API
at `http://localhost:8000` by default.

Stop the services with:

```bash
docker compose down
```

The PostgreSQL data remains in the `postgres_data` Docker volume.
Use `docker compose logs -f app` to inspect startup errors. To run from the
repository root instead, use:

```bash
docker compose --env-file backend/.env -f backend/compose.yaml up --build
```

## Run locally

Python 3.13 is used by the backend container.

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements-dev.txt
```

These activation instructions are for Windows Git Bash. On Linux/macOS use
`source .venv/bin/activate`. Create `.env` if needed and update
`CORVUS_DATABASE_URL` to match the configured PostgreSQL user, password, and
published port, using host `localhost`. Compose supplies its own URL using `db`.

Start PostgreSQL through Compose, apply migrations, and run FastAPI:

```bash
docker compose up -d db
alembic upgrade head
uvicorn app.main:app --reload
```

## Configuration

Settings use the `CORVUS_` prefix and can be supplied through environment
variables or `backend/.env`.

Important values:

| Variable | Description |
| --- | --- |
| `CORVUS_DATABASE_URL` | SQLAlchemy database connection URL |
| `CORVUS_JWT_SECRET_KEY` | Secret used to sign JWTs |
| `CORVUS_DEBUG` | Enables local debug behavior |
| `CORVUS_CORS_ORIGINS` | JSON list of allowed frontend origins |
| `CORVUS_ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime |
| `CORVUS_REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-session lifetime |

Never commit `backend/.env` or use the example secrets in production.

Refresh cookies are HttpOnly, SameSite=Lax, scoped to `/auth`, and Secure when
debug is false. For local HTTP development, set `CORVUS_DEBUG=true` if needed
for cookie handling. Production should use HTTPS and debug false.

Compose uses `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and
`POSTGRES_PORT` for the database, and `BACKEND_PORT` for the API port (default
8000). It forwards only the settings listed in `app.environment` in
`compose.yaml`. To override token lifetimes inside the container, add those
variables there too; host `.env` entries alone are not automatically forwarded.

## Database migrations

Apply migrations:

```bash
alembic upgrade head
```

Create a migration after changing SQLAlchemy models:

```bash
alembic revision --autogenerate -m "describe the change"
```

Review generated migrations before applying them. Existing migration history
should not be rewritten.

## Tests and quality checks

Run the unit suite without requiring PostgreSQL:

```bash
python scripts/run_unit_tests.py
```

Check the muscle-group hierarchy and exercise-role migrations on isolated PostgreSQL:

```bash
python scripts/run_migration_tests.py
```

This requires a running Docker daemon and a local `postgres:18` image. The runner
creates a temporary container on a loopback port and removes it after the tests.
It does not use the application database or `backend/.env` credentials. Tests
cover the historical Alembic chain, upgrade/downgrade/repeated upgrade, seed
identity preservation, PostgreSQL constraints, and refusal before data loss.

Run the concurrent transaction tests on isolated PostgreSQL:

```bash
CORVUS_RUN_POSTGRES_MIGRATION_TESTS=1 python -m pytest -q \
  tests/test_workout_template_locking_postgres.py \
  tests/test_workout_session_locking_postgres.py
```

Run all configured tests, enabling the isolated PostgreSQL tests:

```bash
CORVUS_DATABASE_URL='sqlite+aiosqlite:///:memory:' \
  CORVUS_RUN_POSTGRES_MIGRATION_TESTS=1 pytest -q
```

The completed exercise feature was verified with 939 passing tests. The
database URL above keeps the ordinary test database and connection check in
memory; the PostgreSQL fixtures create separate disposable databases.

Run formatting and lint checks:

```bash
ruff check .
ruff format --check .
```

Check an initialized local PostgreSQL database:

```bash
alembic current
alembic check
```

The exercise feature migration head is `db1bc1eed9ac`.

Run these commands from `backend/` with the virtual environment activated.
Unit tests use in-memory SQLite; they do not replace PostgreSQL migration checks.
Template tests cover validation, ownership, nested persistence, PATCH,
cascading deletion, and transaction rollback.
Workout tests also cover selection of active exercises, historical snapshots,
and the muscle-summary contract, including completed working sets, root-level
counting, and archived exercise references.
