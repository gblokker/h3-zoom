# Project instructions

These instructions apply to the entire repository. Follow them when creating or changing project code.

## Stack and repository layout

- `frontend/`: React frontend using TypeScript and Vite.
- `api/`: Python FastAPI backend.
- `worker/`: Python worker consuming jobs from RabbitMQ.
- `database/`: Alembic configuration and database migrations.
- PostgreSQL is the application database.
- Use SQLAlchemy's async ORM with `asyncpg` for PostgreSQL access. Share database model definitions between the API and worker rather than duplicating them.
- RabbitMQ is the job queue between the application and worker.
- Use `uv` for Python dependency management, lockfiles, and running Python commands. Keep dependencies declared in `pyproject.toml` and commit the corresponding `uv.lock` files.
- All application services run in Docker containers. The root `docker-compose.yml` must start the complete application and its dependencies for local development.

## FastAPI backend

Organize the backend under `api/` with these directories:

```text
api/
  routers/
  schemas/
  core/
    db.py
    settings.py
  crud/
  models/
  middleware/
```

- `routers/`: API routes and request handling. Define endpoints with `async def`.
- `schemas/`: Pydantic request and response schemas.
- `core/db.py`: Async database connection and session management, including request-scoped dependencies and cleanup.
- `core/settings.py`: A Pydantic settings object containing all backend settings, initialized from environment variables.
- `crud/`: Async database access and persistence operations.
- `models/`: Database models.
- `middleware/`: HTTP middleware.
- Keep route handlers focused on request handling and delegate database operations to `crud/`.
- All application database operations must use an async driver and async APIs. Await database calls; do not use synchronous database clients in endpoints or other application paths.
- Do not perform blocking I/O inside async request handlers.
- Read application configuration through the settings object rather than accessing environment variables throughout the codebase. Do not hardcode credentials or environment-specific connection details.

## React frontend

Use TypeScript for frontend code and Vite for development and builds.

Organize frontend source code into separate directories:

```text
frontend/src/
  hooks/
  components/
  pages/
  services/
```

- `hooks/`: Custom React hooks.
- `components/`: Reusable UI components.
- `pages/`: Page-level components.
- `services/`: API calls and other service integration code.
- Keep CSS in separate files associated with the relevant component or page, preferably alongside it. Do not put component styles inline or embed CSS in component code.
- Keep API request logic in services and consume it through hooks or components as appropriate.

## Python worker

- Receive and process jobs through RabbitMQ using `aio-pika` directly, without a separate task framework.
- Define a Pydantic settings object containing all worker settings, initialized from environment variables.
- Read worker configuration through that settings object.
- Use async database connections and async database operations throughout the worker.
- Avoid blocking I/O in async job-processing code.

## Python tests

- Place API tests under `api/tests/` and worker tests under `worker/tests/`.
- Mirror source package directories within each service's `tests/` folder, using `test_<module>.py` for each source module without adding a directory for the module itself. For example, tests for `api/models/job.py` belong in `api/tests/models/test_job.py` (`tests.models.test_job`), tests for `api/core/db.py` belong in `api/tests/core/test_db.py`, and tests for `worker/main.py` belong in `worker/tests/test_main.py`.
- Use pytest with pytest-asyncio for Python tests. Organize test cases in plain classes named `Test...`, with methods named `test_...`; use pytest fixtures for setup and cleanup, plain assertions, and `pytest.raises` for expected exceptions. Do not import or use `unittest`, including `unittest.mock`, or mocking libraries that wrap it. Use pytest's `monkeypatch` with small, focused callables or objects instead.
- Test application contracts and decisions, not behavior already guaranteed by dependencies. Avoid separate CRUD or model tests when endpoint or worker tests already exercise the same behavior.
- Combine variations of one rule with pytest's `subtests` fixture and fresh state per case. Keep distinct failure guarantees separate rather than building large tests that exercise unrelated scenarios.
- Tests must run without `.env` files, configured environment variables, Docker, PostgreSQL, RabbitMQ, or network access. Provide deterministic settings in `conftest.py` before application modules are imported, disable dotenv loading, and replace database engine/session factories and RabbitMQ connections. Fail immediately if a test attempts an unmocked external connection.
- Keep test doubles limited to the boundaries used by the application. Do not implement an in-memory database or broker to simulate dependency behavior. Test application decisions, query construction, sequencing, and error propagation; do not claim that mocked tests verify real database constraints, migrations, transaction rollback, concurrent locks, or broker delivery. Remove tests that would only check the doubles themselves.

## Database migrations

- Manage database schema versions through Alembic.
- Store Alembic configuration and revisions under `database/`.
- Include an Alembic migration for every database schema change.
- Do not use application startup calls such as `create_all()` as a replacement for migrations.
- Ensure migrations and application models use the same schema definitions.

## Docker and local startup

- Docker Compose targets local development only; production deployment configuration is outside its scope.
- Provide Docker build configuration for the frontend, backend, and worker.
- Support frontend and backend hot reload in development containers, with source changes available through bind mounts or an equivalent development workflow.
- Define the frontend, backend, worker, PostgreSQL, and RabbitMQ services in the root `docker-compose.yml`.
- `docker compose up --build` must start the full app, including applying the required database migrations before services start using the schema.
- Use health checks and readiness dependencies where needed so startup does not rely on arbitrary sleep durations.
- Persist PostgreSQL and RabbitMQ data in Docker volumes.
- Supply configuration through environment variables. Keep secrets out of version control and provide an `.env.example` documenting required variables when implementing configuration.
- Document startup commands and any required environment setup in `README.md`.

## Implementation decisions

- Do not treat this file as a request to scaffold or implement the app immediately.
- Follow existing project choices for tools and libraries when present. If a consequential choice is still unspecified, ask for clarification before committing the project to it.
