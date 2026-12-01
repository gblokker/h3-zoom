FROM python:3.14-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS build

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never

COPY worker/pyproject.toml worker/uv.lock ./worker/
RUN uv sync --project worker --frozen --no-dev

FROM base AS runtime

ENV PATH="/opt/venv/bin:$PATH"
RUN groupadd --gid 10001 app && \
    useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /opt/venv /opt/venv
COPY api/__init__.py ./api/__init__.py
COPY api/models ./api/models
COPY worker ./worker

USER 10001:10001
CMD ["python", "-m", "worker.main"]
