# H3 Zoom

The database foundation uses PostgreSQL, SQLAlchemy's async ORM with `asyncpg`,
and Alembic. API endpoints, the frontend, and the worker are not implemented yet.

## Start locally

```sh
cp .env.example .env
docker compose up --build
```

Set the credentials in `.env` first; keep `DATABASE_URL` consistent with the
`POSTGRES_*` values. Use URL-safe local credentials because Compose interpolates
them into its connection URL. PostgreSQL data persists in a Docker volume.
The `migrate` service waits for PostgreSQL to become healthy, applies all
migrations, and exits successfully. Future application services must depend on
`migrate` with `condition: service_completed_successfully`.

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

## Model

`api.models.Job` maps to `jobs` and is shared by the API and future worker:

| Column | Type | Behavior |
| --- | --- | --- |
| `id` | UUID | Primary key, generated automatically |
| `original_data` | TEXT | Required |
| `status` | PostgreSQL enum | Required; `pending` (default), `failure`, `processing`, `done` |
| `created_at` | TIMESTAMPTZ | Required; defaults to the database transaction's current time |
| `finished_at` | TIMESTAMPTZ | Optional; set when processing ends in `done` or `failure` |

Both ORM inserts and direct SQL inserts receive UUID and status defaults.
Timestamps are timezone-aware. Processing code must explicitly set `finished_at`
when it records a terminal status. Migration `0002` gives existing rows the
migration time as `created_at`; their original creation and finish times are
unknown, so `finished_at` remains empty.
Import models from `api.models`; do not duplicate them in the worker.
Use `api.core.db.get_session` as the API session dependency and
`get_session_factory()` for worker sessions. Explicitly commit writes and call
`dispose_engine()` during service shutdown.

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

Run the database integration checks against a migrated database (test writes
are rolled back):

```sh
uv run --project api python -m unittest discover -s api/tests -t . -v
```
