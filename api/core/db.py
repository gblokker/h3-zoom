from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from api.core.settings import settings


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(str(settings.database_url), pool_pre_ping=True)


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped session; callers explicitly commit successful writes."""
    async with get_session_factory()() as session:
        yield session


async def dispose_engine() -> None:
    """Call from the API or worker shutdown lifecycle."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
