import asyncio
import os
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator
from uuid import uuid4

os.environ.setdefault(
    "CORVUS_DATABASE_URL",
    "sqlite+aiosqlite:///:memory:",
)
os.environ.setdefault(
    "CORVUS_JWT_SECRET_KEY",
    "unit-test-only-secret-key-with-at-least-32-bytes",
)
os.environ.setdefault("CORVUS_CORS_ORIGINS", '["http://localhost:5173"]')

import pytest
import pytest_asyncio
from app.api.dependencies.database import get_db_session

# Import registers all models in Base.metadata.
from app.db import models  # noqa: F401
from app.db.base import Base
from app.main import app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool


def pytest_asyncio_loop_factories(
    config: pytest.Config,
    item: pytest.Item,
) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    if sys.platform == "win32":
        return {"selector": asyncio.SelectorEventLoop}

    return {"default": asyncio.new_event_loop}


def _docker(*arguments: str) -> str:
    result = subprocess.run(
        ["docker", *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


@pytest.fixture(scope="module")
def postgres_engine() -> Iterator[Engine]:
    if os.environ.get("CORVUS_RUN_POSTGRES_MIGRATION_TESTS") != "1":
        pytest.skip("Set CORVUS_RUN_POSTGRES_MIGRATION_TESTS=1 to enable PostgreSQL")

    container = f"corvus-postgres-test-{uuid4().hex[:12]}"
    _docker(
        "run",
        "--detach",
        "--rm",
        "--pull",
        "never",
        "--name",
        container,
        "--label",
        "corvus.test=postgres",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "--env",
        "POSTGRES_DB=corvus_migration_test",
        "postgres:18",
    )
    engine = None
    try:
        address = _docker("port", container, "5432/tcp")
        assert address.startswith("127.0.0.1:")
        url = URL.create(
            "postgresql+psycopg",
            username="postgres",
            host="127.0.0.1",
            port=int(address.rsplit(":", 1)[1]),
            database="corvus_migration_test",
        )
        engine = create_engine(url, connect_args={"connect_timeout": 2})
        deadline = time.monotonic() + 30
        while True:
            try:
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                break
            except OperationalError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)
        yield engine
    finally:
        if engine is not None:
            engine.dispose()
        _docker("stop", "--time", "1", container)


@pytest_asyncio.fixture
async def postgres_sessions(
    postgres_engine: Engine,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(postgres_engine.url)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(
        dbapi_connection,
        _connection_record,
    ) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def api_client(
    db_session: AsyncSession,
) -> AsyncIterator[AsyncClient]:
    async def override_get_db_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db_session] = override_get_db_session
    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(
            transport=transport,
            base_url="https://test",
        ) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db_session, None)
