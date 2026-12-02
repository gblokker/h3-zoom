from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from worker.core.settings import settings

engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
session_factory = async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def job_session() -> AsyncGenerator[AsyncSession]:
    """Commit on success; roll back on errors or cancellation and release locks."""
    async with session_factory.begin() as session:
        yield session
