import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base, enable_sqlite_foreign_keys, get_db
from app.main import app
from app.models import AlertEvent


@pytest.mark.asyncio
async def test_node_crud_and_transactional_onboarding():
    test_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    enable_sqlite_foreign_keys(test_engine)
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    test_sessions = async_sessionmaker(test_engine, expire_on_commit=False)

    async def override_get_db():
        async with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/nodes",
                json={"hostname": "core-rtr-01", "ip_address": "10.10.1.1"},
            )
            assert created.status_code == 201
            node_id = created.json()["id"]

            by_id = await client.get(f"/nodes/{node_id}")
            by_hostname = await client.get("/nodes/by-hostname/core-rtr-01")
            assert by_id.status_code == 200
            assert by_hostname.json()["id"] == node_id

            listed = await client.get("/nodes")
            assert listed.status_code == 200
            assert listed.json()[0]["alerts"] == [
                {"id": 1, "severity": "INFO", "message": "Onboarded"}
            ]

            updated = await client.patch(
                f"/nodes/{node_id}/status", json={"status": "MAINTENANCE"}
            )
            assert updated.status_code == 200
            assert updated.json()["status"] == "MAINTENANCE"

            deleted = await client.delete(f"/nodes/{node_id}")
            assert deleted.status_code == 204
            assert (await client.get(f"/nodes/{node_id}")).status_code == 404
            async with test_sessions() as session:
                alert_count = await session.scalar(
                    select(func.count()).select_from(AlertEvent)
                )
            assert alert_count == 0
    finally:
        app.dependency_overrides.clear()
        await test_engine.dispose()