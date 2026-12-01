"""Isolate configuration and external connections before application imports."""

import socket
from types import SimpleNamespace
from typing import NoReturn

import aio_pika
import pytest
import sqlalchemy.ext.asyncio
from pydantic_settings.sources import DotEnvSettingsSource


def pytest_configure(config: pytest.Config) -> None:
    # Autouse fixtures run too late for modules that initialize settings on import.
    patches = pytest.MonkeyPatch()
    config.add_cleanup(patches.undo)
    patches.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@invalid/test")
    patches.setenv("RABBITMQ_URL", "amqp://test:test@invalid/")
    patches.setattr(DotEnvSettingsSource, "_read_env_files", lambda self: {})

    def unexpected_connection(*args: object, **kwargs: object) -> NoReturn:
        pytest.fail(
            "External connections must be replaced by test fixtures", pytrace=False
        )

    async def unexpected_broker(*args: object, **kwargs: object) -> NoReturn:
        unexpected_connection()

    async def dispose() -> None:
        pass

    class UnavailableSessions:
        def __call__(self, *args: object, **kwargs: object) -> NoReturn:
            unexpected_connection()

        def begin(self) -> NoReturn:
            unexpected_connection()

    patches.setattr(
        sqlalchemy.ext.asyncio,
        "create_async_engine",
        lambda *args, **kwargs: SimpleNamespace(
            connect=unexpected_connection, dispose=dispose
        ),
    )
    patches.setattr(
        sqlalchemy.ext.asyncio,
        "async_sessionmaker",
        lambda *args, **kwargs: UnavailableSessions(),
    )
    patches.setattr(aio_pika, "connect_robust", unexpected_broker)
    patches.setattr(socket.socket, "connect", unexpected_connection)
    patches.setattr(socket.socket, "connect_ex", unexpected_connection)
