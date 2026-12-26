import os
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from solace.config import Settings, get_settings
from solace.db.session import create_engine, get_db_session, get_db_session_factory
from solace.main import create_app

SERVER_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEST_DATABASE_URL = (
    "postgresql+asyncpg://solace:solace@127.0.0.1:5432/solace_test"
)


def _get_test_database_url() -> str:
    return (
        os.environ.get("TEST_DATABASE_URL")
        or get_settings().test_database_url
        or DEFAULT_TEST_DATABASE_URL
    )


async def _ensure_database_exists(database_url: str) -> None:
    """Create the target Postgres database if it does not already exist."""
    url = make_url(database_url)
    db_name = url.database
    if not db_name:
        return

    admin_url = url.set(database="postgres")
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": db_name},
                )
            ).scalar_one_or_none()
            if not exists:
                # Quote identifier defensively in case the DB name contains hyphens.
                safe_name = db_name.replace('"', '""')
                await conn.execute(text(f'CREATE DATABASE "{safe_name}"'))
    finally:
        await admin_engine.dispose()


@pytest.fixture(scope="session")
async def test_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Create a session-scoped Postgres engine and apply Alembic migrations."""
    database_url = _get_test_database_url()
    await _ensure_database_exists(database_url)
    engine = create_engine(database_url)

    alembic_cfg = Config(str(SERVER_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(SERVER_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)

    async with engine.begin() as connection:

        def _upgrade(sync_conn: object) -> None:
            alembic_cfg.attributes["connection"] = sync_conn
            command.upgrade(alembic_cfg, "head")

        await connection.run_sync(_upgrade)

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Provide a clean async session per test by truncating tables beforehand."""
    async with test_engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE threads, mcp_servers CASCADE"))

    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_factory() as session:
        yield session


@pytest.fixture
async def async_client(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> AsyncGenerator[AsyncClient, None]:
    """FastAPI AsyncClient wired to the isolated test DB session."""
    app = create_app(Settings(_env_file=None))
    test_session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async def _override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    def _override_get_db_session_factory() -> async_sessionmaker[AsyncSession]:
        return test_session_factory

    app.dependency_overrides[get_db_session] = _override_get_db_session
    app.dependency_overrides[get_db_session_factory] = _override_get_db_session_factory
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
