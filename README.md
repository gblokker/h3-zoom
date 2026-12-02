# Distributed full stack app

## Architecture

The React frontend (`frontend/`) uses TypeScript and Vite. It calls the FastAPI
backend (`api/`) through an `/api` proxy. The API and worker share SQLAlchemy
models from `api/models/` and access PostgreSQL asynchronously using `asyncpg`.
The worker (`worker/`) consumes RabbitMQ messages directly with `aio-pika`.
Alembic manages schema changes in `database/`.

```mermaid
flowchart LR
    Frontend["Frontend<br/>React + TypeScript"] <-->|"Create jobs / fetch results via HTTP"| API["API<br/>FastAPI"]
    API -->|"Publish job ID"| RabbitMQ["RabbitMQ<br/>durable jobs queue"]
    RabbitMQ -->|"Consume job"| Worker["Worker<br/>aio-pika"]
    API <-->|"Save jobs / read results"| PostgreSQL[(PostgreSQL)]
    Worker -->|"Load job / commit status and score"| PostgreSQL
```

1. The frontend submits job input. The API commits a `pending` job, then publishes
   its ID as a persistent message to the durable `jobs` queue.
2. The worker locks the job row, processes it, and commits the final status
   (`done` or `failure`), finish time, and score on success before acknowledging
   the message. The current score calculation returns `1.0` after a two-second
   simulated processing delay.
3. The frontend fetches jobs through the API on load, page changes, job creation,
   or **Refresh**. Results are read from PostgreSQL; there is no automatic polling.

Known limitations:

- Saving a job and publishing its message are separate operations. A publish
  failure can leave a saved job pending; the API returns HTTP 503 with the job ID
  when delivery cannot be confirmed. An outbox is intentionally omitted to keep
  the app simple.
- The worker has no application-level startup retry/backoff loop. Restarting the
  process after fatal startup errors is left to infrastructure. Established
  RabbitMQ connections use `aio-pika`'s robust reconnection support.

## Run locally

Install Docker with Docker Compose. From the repository root:

```sh
cp .env.example .env
# Edit .env and choose URL-safe PostgreSQL and RabbitMQ credentials.
docker compose up --build
```

Compose starts PostgreSQL, RabbitMQ, migrations, the API, worker, frontend, and
pgAdmin. Health checks gate startup, and migrations must succeed before the API
and worker start. PostgreSQL, RabbitMQ, and pgAdmin data persist in Docker volumes.

| Service | Default URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| API documentation | http://localhost:8000/docs |
| RabbitMQ management | http://localhost:15672 (use the credentials in `.env`) |
| pgAdmin | http://localhost:5050 (database connection is preconfigured) |

The API reloads on source changes. Rebuild the frontend or worker after changes
with `docker compose up -d --build frontend worker`. Stop the app with
`docker compose down`; named data volumes are retained.

For frontend hot reload on the host, install Node.js 24, keep the API running,
and run `npm ci` followed by `npm run dev` from `frontend/`. Stop the Compose
frontend first with `docker compose stop frontend` to free port 5173. Vite proxies
`/api` to `http://localhost:8000`; override `API_PROXY_TARGET` in
`frontend/.env.local` if needed.

## Tests, mypy, and Ruff

Host Python commands require Python 3.14+ and `uv`. Run these from the repository
root; each service has its own locked environment and development dependencies:

```sh
uv sync --project api --frozen
uv sync --project worker --frozen

# Tests
uv run --project api --frozen pytest api/tests
uv run --project worker --frozen pytest worker/tests

# Type checking
uv run --project api --frozen mypy --config-file api/pyproject.toml api
uv run --project worker --frozen mypy --config-file worker/pyproject.toml worker

# Lint and formatting checks
uv run --project api --frozen ruff check api
uv run --project api --frozen ruff format --check api
uv run --project worker --frozen ruff check worker
uv run --project worker --frozen ruff format --check worker
```

Tests use pytest and pytest-asyncio with database and broker boundaries replaced.
They require no `.env`, running services, Docker, or network access, and do not
verify real PostgreSQL transactions or RabbitMQ delivery. Static checks also
require no running services. To type-check and build the frontend, run `npm ci`
and `npm run build` from `frontend/`.

## Alembic

Compose applies migrations automatically at startup. To apply them again after
changing migration files:

```sh
docker compose run --build --rm migrate
```

For host commands, sync the API environment as above, keep PostgreSQL running,
and uncomment `DATABASE_URL` and `RABBITMQ_URL` in the root `.env`, matching your
credentials and published host ports. Alembic loads the shared API settings,
which require both URLs, but only connects to PostgreSQL. From the repository root:

```sh
uv run --project api --frozen alembic -c database/alembic.ini upgrade head
uv run --project api --frozen alembic -c database/alembic.ini current
uv run --project api --frozen alembic -c database/alembic.ini check
uv run --project api --frozen alembic -c database/alembic.ini revision --autogenerate -m "Describe schema change"
```

Include a migration for every schema change and review generated revisions before
applying them. Alembic uses the same model metadata as the API and worker.

## AI usage

See [AI.md](AI.md) for how AI was used to build this application, including feature
prompts, code reviews, and manual adjustments to generated code.

## AWS

Deploy the frontend, FastAPI backend, and worker as separate ECS services on Fargate, with images stored in ECR. A public Application Load Balancer routes traffic to Nginx, which serves the frontend and proxies /api requests to the private backend through ECS Service Connect. Use RDS for PostgreSQL, Amazon MQ for RabbitMQ, Secrets Manager for credentials, and CloudWatch for logs.

![AWS deployment architecture for a distributed app](docs/aws_distributed_app.drawio.png)