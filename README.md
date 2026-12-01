# H3 Zoom

The database foundation uses PostgreSQL, SQLAlchemy's async ORM with `asyncpg`,
and Alembic. The FastAPI backend provides job creation and read endpoints, and
the RabbitMQ worker processes jobs. The React frontend uses TypeScript and Vite
to create jobs and display their status.

## Start locally

```sh
cp .env.example .env
docker compose up --build
```

Set the credentials in `.env` first; keep `DATABASE_URL` consistent with the
`POSTGRES_*` values. Use URL-safe local credentials because Compose interpolates
them into its connection URL. PostgreSQL data persists in a Docker volume.
The `migrate` service waits for PostgreSQL to become healthy, applies all
migrations, and exits successfully. The API waits for PostgreSQL readiness and
successful migration completion and RabbitMQ readiness before starting.
The worker waits for the same dependencies.
The frontend waits for the API to become healthy.

## Frontend

Open http://localhost:5173 (override `FRONTEND_PORT` in `.env` if needed).
Click **Create job** to open the input dialog, enter job input, and submit.
The table displays at most 10 jobs
per page, newest first, with **Previous** and **Next** controls. Use **Refresh**
to update the current page. There is no polling; a comment in `useJobs.ts`
notes where it could be added. Creating a job also refreshes the current page;
new jobs appear at the start of the list, and a success message shows their ID.

The frontend uses native `fetch` in `frontend/src/services/api.ts`. Browser
requests go to `/api`; Nginx proxies them to the backend, so no CORS configuration
is needed. Compose sets `API_PROXY_TARGET` to `http://api:8000` and Nginx reads
it through its configuration template at startup. The Docker build uses Node
to type-check and build the app, then copies only the static output into an
Nginx runtime image running as UID/GID `101:101` on port 8080. No Node.js or
Vite dev server runs in the final image. Rebuild after frontend changes:

```sh
docker compose up -d --build frontend
```

For frontend development with hot reload on the host, install Node.js 24 and run:

```sh
cd frontend
npm ci
npm run dev
```

The API must be running. Vite's host proxy defaults to `http://localhost:8000`;
set `API_PROXY_TARGET` in `frontend/.env.local` if the API uses a different host
or port. This variable is used only by Vite, not exposed to browser code.
Run `npm run build` to type-check and build the frontend. The resulting `dist/`
is static output; serving it separately requires forwarding `/api` to FastAPI.

## FastAPI

The API runs at http://localhost:8000, with interactive documentation at
http://localhost:8000/docs. Set `API_PORT` in `.env` to change the host port.

`api/Dockerfile` uses a build stage to install locked dependencies with `uv`
and copies the resulting virtual environment into the runtime image. It runs
Uvicorn. Compose enables hot reload with a source bind mount for development.
Rebuild after dependency changes:

```sh
docker compose up -d --build api
```

## pgAdmin

Open http://localhost:5050. pgAdmin runs in desktop mode without a login or
master-password prompt. Expand the **H3 Zoom** server to access the database;
its connection and password are configured from `POSTGRES_USER`,
`POSTGRES_PASSWORD`, and `POSTGRES_DB`. No additional `.env` variables are needed.

The UI is bound to localhost for local development. pgAdmin preferences persist
in the `pgadmin_data` volume. The server registration is defined as inline JSON
in Compose and refreshed on startup; manually added server registrations are
replaced. pgAdmin reads the database password from its container environment
when connecting. No bootstrap script or password file is needed.

After updating the configuration, recreate pgAdmin with:

```sh
docker compose up -d --force-recreate pgadmin
```

## RabbitMQ

Add the `RABBITMQ_*` variables from `.env.example` to your `.env` if you already
have one, and choose a password before starting Compose.

Open http://localhost:15672 for the management UI and log in with
`RABBITMQ_USER` and `RABBITMQ_PASSWORD`. The AMQP broker is available on
`localhost:5672` from the host and `rabbitmq:5672` from other Compose services.
Both published ports are bound to localhost; override `RABBITMQ_PORT` or
`RABBITMQ_MANAGEMENT_PORT` in `.env` if needed.

RabbitMQ data persists in the `rabbitmq_data` volume. The configured credentials
initialize a new data volume; changing them in `.env` does not update existing
RabbitMQ users. Future services that need RabbitMQ should depend on `rabbitmq`
with `condition: service_healthy`.

Host Python commands also require `RABBITMQ_URL` in `.env` (see `.env.example`).
Compose supplies the API's internal broker URL using `RABBITMQ_USER` and
`RABBITMQ_PASSWORD`; use URL-safe credentials or URL-encode special characters.

## Model

`api.models.Job` maps to `jobs` and is shared by the API and worker:

| Column | Type | Behavior |
| --- | --- | --- |
| `id` | UUID | Primary key, generated automatically |
| `original_data` | TEXT | Required |
| `score` | FLOAT | Optional; calculated by the worker on successful processing |
| `status` | PostgreSQL enum | Required; `pending` (default), `failure`, `processing`, `done` |
| `created_at` | TIMESTAMPTZ | Required; defaults to the database transaction's current time |
| `finished_at` | TIMESTAMPTZ | Optional; set when processing ends in `done` or `failure` |

Both ORM inserts and direct SQL inserts receive UUID and status defaults.
Timestamps are timezone-aware. Processing code must explicitly set `finished_at`
when it records a terminal status. Migration `0002` gives existing rows the
migration time as `created_at`; their original creation and finish times are
unknown, so `finished_at` remains empty.
Migration `0003` adds `score`; existing and new jobs have no score until calculated.
Import models from `api.models`; do not duplicate them in the worker.
Use `api.core.db.SessionDep` for route parameters (for example,
`async def read_jobs(db: SessionDep): ...`). This uses FastAPI's `Depends` and
`yield` pattern to provide one async session per request and close it afterward,
rolling back any uncommitted transaction. Explicitly commit successful writes.
The engine and session factory are shared at module scope without caching
decorators; creating the engine does not open a database connection.
The API lifespan handler awaits `engine.dispose()` at shutdown.
The worker manages its own async engine and transaction-scoped sessions in
`worker.core.db` and disposes its engine on shutdown.

## Worker

The worker starts with `docker compose up --build` and consumes the durable
`jobs` queue using `aio-pika`. Each message contains `{"job_id": "<UUID>"}`.
`worker.core.settings` reads `DATABASE_URL` and `RABBITMQ_URL` from the environment;
Compose supplies both. `worker.crud.jobs` owns database operations, while
`worker.main` receives messages and handles processing.

Each job runs in one database transaction. A `SELECT ... FOR UPDATE` locks the
requested row before setting `processing`, awaiting a nonblocking two-second
delay, then calculating the score and saving it together with `done` and
`finished_at` in one update. `worker.crud.jobs.update_job` accepts an optional
score; omitting it preserves the existing score.
`worker.score.calculate_score()` currently always returns `1.0`.
Processing exceptions roll back the score and other changes within a
savepoint and set `failure` and `finished_at` while retaining the row lock.
The lock is released only when the outer transaction commits or rolls back.
Other sessions therefore see the previous status until the final status commits;
the intermediate `processing` status is not externally visible.

The message is acknowledged only after commit. Completed or failed jobs are
skipped on duplicate delivery. Invalid messages are rejected without requeue;
messages for missing rows are logged and acknowledged. Infrastructure failures
that prevent committing a final status cause rollback and requeue. Cancellation
also rolls back, allowing redelivery instead of leaving a job stuck processing.

Rebuild after worker changes with `docker compose up -d --build worker`.
To run on the host, set the connection URLs documented in `.env.example`, then:

```sh
uv sync --project worker --frozen
uv run --project worker python -m worker.main
uv run --project worker pytest worker/tests
```

Worker tests mock database sessions and RabbitMQ connections. They check that
locking is requested before processing, completion receives the calculated score,
terminal or missing jobs are skipped, and errors and cancellation reach the
delivery context. Consumer-loop tests check that a failed delivery does not stop
later deliveries and that shutdown disposes the mocked engine. Tests require no
running services or connection configuration.

## Job endpoints

- `POST /jobs` accepts `{"original_data": "job input"}` and returns the created
  job with HTTP 201. It commits the database row with status `pending` first,
  then ensures the durable RabbitMQ queue `jobs` exists and publishes a persistent
  JSON message `{"job_id": "<UUID>"}` with publisher confirmation.
  Atomicity is not guaranteed: the outbox pattern is intentionally omitted to
  avoid complexity. A broker failure or process crash can leave a pending job
  without a message. A broker error returns 503 with the saved `unique_id` in
  `detail`; delivery may be uncertain, so retrying can create another job.
- `GET /jobs/all?limit=50&offset=0` returns `{"jobs": [...]}`, ordered by
  `created_at` descending, then `id` descending to break ties. The default limit
  is 50 (allowed range 1–100), and
  offset defaults to 0 (minimum 0). A page past the end returns an empty list.
- `GET /jobs/{unique_id}` returns one job, or 404 if it does not exist.

Job responses include `unique_id` (the database `id` UUID), `original_data`,
`status`, `score`, `created_at`, and `finished_at`. Invalid UUIDs and pagination values
return 422. The router is registered on `api.main.app`.

## Python development checks

Install the locked development dependencies and run these checks from the
repository root:

```sh
uv sync --project api --frozen
uv sync --project worker --frozen
uv run --project api --frozen ruff check api
uv run --project api --frozen ruff format --check api
uv run --project api --frozen mypy --config-file api/pyproject.toml api
uv run --project worker --frozen ruff check worker
uv run --project worker --frozen ruff format --check worker
uv run --project worker --frozen mypy --config-file worker/pyproject.toml worker
```

Both services configure mypy with the Pydantic plugin and check untyped function
bodies, including tests. Ruff checks imports, common errors, Python upgrades,
and simplifications. These static checks do not require running services or
connection URLs.

## Migrations

Run these commands from the repository root, with PostgreSQL running and `.env`
configured. Python 3.14 and `uv` are required for host commands.

```sh
uv sync --project api --frozen
uv run --project api alembic -c database/alembic.ini upgrade head
uv run --project api alembic -c database/alembic.ini revision --autogenerate -m "Describe schema change"
uv run --project api alembic -c database/alembic.ini check
uv run --project api alembic -c database/alembic.ini downgrade -1
```

Review generated migrations before applying them. Alembic imports the same model
metadata as the application; historical revisions keep their schema definitions
independent of future model changes. No tables are created during app startup.

To apply migrations through Docker after changing code:

```sh
docker compose run --build --rm migrate
```

## Python tests

Python tests use pytest and pytest-asyncio, included in each service's development
dependencies. Each service's `tests/conftest.py` supplies deterministic settings
before application imports, disables dotenv loading, and replaces database and
RabbitMQ connection factories. Unexpected network connections fail immediately.
Tests run without `.env` files, environment setup, Docker, or running services.
HTTP endpoint tests use an in-process ASGI client; test doubles use pytest's
`monkeypatch`, without `unittest` or `unittest.mock`.

The suite covers application decisions, query construction, response mapping,
operation order, and error handling. It does not simulate or verify PostgreSQL
constraints, real transaction rollback or concurrent locking, migration upgrades,
or RabbitMQ delivery semantics. Tests that depended on those guarantees have
been removed rather than replaced with assertions about fabricated behavior.

```sh
uv run --project api pytest api/tests
uv run --project worker pytest worker/tests
```

From inside `api/` or `worker/`, run `uv run pytest` to discover that service's
tests automatically. Add `-k name` to select tests, `-x` to stop at the first failure, or
`--collect-only` to inspect discovery without running tests. Related cases stay
grouped using pytest's built-in subtests.
