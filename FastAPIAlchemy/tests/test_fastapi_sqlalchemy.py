import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from fastapi_sqlalchemy_lab import AlertEvent, Base, DeviceNode, app, get_db


TEST_DB_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite:///./test_netpulse.db")
test_db_url = make_url(TEST_DB_URL)
if test_db_url.get_backend_name() in {"mysql", "mariadb"} and "test" not in (
    test_db_url.database or ""
).lower():
    raise RuntimeError("TEST_DATABASE_URL must point to a database with 'test' in its name")


@pytest_asyncio.fixture
async def test_session() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    try:
        yield session_factory
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def client(test_session: async_sessionmaker[AsyncSession]):
    async def override_get_db():
        async with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_onboard_device_creates_node_and_initial_alert(client: AsyncClient):
    response = await client.post(
        "/devices",
        json={"hostname": "cisco-core-01", "ip_address": "10.20.1.10"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["hostname"] == "cisco-core-01"
    assert data["status"] == "ACTIVE"
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["severity"] == "INFO"


@pytest.mark.asyncio
async def test_duplicate_hostname_returns_409_and_rolls_back_atomically(
    client: AsyncClient,
    test_session: async_sessionmaker[AsyncSession],
):
    payload = {"hostname": "dist-sw-02", "ip_address": "10.20.2.20"}
    first = await client.post("/devices", json=payload)
    assert first.status_code == 201

    duplicate = await client.post("/devices", json=payload)
    assert duplicate.status_code == 409

    async with test_session() as session:
        alert_count = (
            await session.execute(select(func.count(AlertEvent.id)))
        ).scalar_one()
    assert alert_count == 1


@pytest.mark.asyncio
async def test_update_status_appends_warning_alert_and_lists_devices(
    client: AsyncClient,
):
    created_response = await client.post(
        "/devices",
        json={"hostname": "wan-gw-01", "ip_address": "172.16.0.1"},
    )
    device_id = created_response.json()["id"]

    patch_response = await client.patch(
        f"/devices/{device_id}/status?new_status=MAINTENANCE"
    )
    assert patch_response.status_code == 200
    updated = patch_response.json()
    assert updated["status"] == "MAINTENANCE"
    assert len(updated["alerts"]) == 2
    assert updated["alerts"][-1]["severity"] == "WARNING"

    list_response = await client.get("/devices")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


@pytest.mark.asyncio
async def test_update_nonexistent_device_returns_404(client: AsyncClient):
    response = await client.patch("/devices/9999/status?new_status=OFFLINE")
    assert response.status_code == 404