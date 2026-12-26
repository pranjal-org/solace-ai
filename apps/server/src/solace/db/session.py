from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from solace.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def create_engine(database_url: str) -> AsyncEngine:
    """Create a configured async SQLAlchemy engine.

    Args:
        database_url: Async SQLAlchemy connection URL (e.g., ``postgresql+asyncpg://...``).

    Returns:
        Async engine configured with ``pool_pre_ping=True``.
    """
    return create_async_engine(database_url, pool_pre_ping=True)


def get_engine() -> AsyncEngine:
    """Return the lazily initialized global async engine."""
    global _engine
    if _engine is None:
        _engine = create_engine(get_settings().database_url)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the lazily initialized global async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def dispose_engine() -> None:
    """Dispose the global async engine and reset cached references."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
    _session_factory = None


def get_db_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the global async session factory for FastAPI dependencies.

    Useful for streaming endpoints that open short-lived sessions before and
    after an LLM stream instead of holding a connection open throughout.
    """
    return get_session_factory()


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session for FastAPI request dependencies."""
    async with get_session_factory()() as session:
        yield session
