FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv

COPY api/pyproject.toml api/uv.lock ./api/
RUN uv sync --project api --frozen --no-dev

COPY api ./api
COPY database ./database

CMD ["uv", "run", "--project", "api", "--frozen", "--no-dev", "alembic", "-c", "database/alembic.ini", "upgrade", "head"]
