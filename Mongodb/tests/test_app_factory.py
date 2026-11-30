import asyncio

from app.config import Settings
from app.main import create_app
from app.repositories.device_repository import InMemoryDeviceRepository


def test_mongodb_backend_initializes_indexes_and_closes_client(
    monkeypatch,
) -> None:
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="devices_test",
        alerts_collection="alerts_test",
        repository_backend="mongodb",
    )
    repository = InMemoryDeviceRepository()
    calls: list[str] = []

    class FakeClient:
        def close(self) -> None:
            calls.append("close")

    client = FakeClient()
    database = object()
    monkeypatch.setattr(
        "app.main.create_mongo_client",
        lambda got_settings: calls.append("client") or client,
    )
    monkeypatch.setattr(
        "app.main.get_database",
        lambda got_client, got_settings: calls.append("database") or database,
    )
    monkeypatch.setattr(
        "app.main.ensure_indexes",
        lambda got_database, got_settings: calls.append("indexes"),
    )
    monkeypatch.setattr(
        "app.main.MongoDeviceRepository",
        lambda got_database, got_settings: calls.append("repository")
        or repository,
    )

    application = create_app(settings)

    async def exercise_lifespan() -> None:
        async with application.router.lifespan_context(application):
            assert calls == ["client", "database", "indexes", "repository"]
            assert application.state.device_service._repository is repository
        assert calls[-1] == "close"

    asyncio.run(exercise_lifespan())


def test_repository_dependency_skips_backend_setup() -> None:
    repository = InMemoryDeviceRepository()
    application = create_app(repository=repository)

    async def exercise_lifespan() -> None:
        async with application.router.lifespan_context(application):
            assert application.state.device_service._repository is repository

    asyncio.run(exercise_lifespan())
