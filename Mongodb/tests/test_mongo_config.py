import pytest

from app.config import Settings, get_settings
from app.db import mongo
from app.db import init_mongo


def test_get_settings_reads_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MONGODB_URI", "mongodb://example.test:27017")
    monkeypatch.setenv("MONGODB_DB_NAME", "test_netpulse")
    monkeypatch.setenv("DEVICES_COLLECTION", "test_devices")
    monkeypatch.setenv("ALERTS_COLLECTION", "test_alerts")

    assert get_settings() == Settings(
        mongodb_uri="mongodb://example.test:27017",
        mongodb_db_name="test_netpulse",
        devices_collection="test_devices",
        alerts_collection="test_alerts",
    )


def test_get_database_selects_configured_database() -> None:
    class FakeClient:
        def __getitem__(self, name: str) -> str:
            return name

    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="test_netpulse",
        devices_collection="devices",
        alerts_collection="alerts",
    )

    assert mongo.get_database(FakeClient(), settings) == "test_netpulse"


def test_mongo_client_context_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        closed = False

        def close(self) -> None:
            self.closed = True

    client = FakeClient()
    monkeypatch.setattr(mongo, "create_mongo_client", lambda _settings: client)
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse",
        devices_collection="devices",
        alerts_collection="alerts",
    )

    with mongo.mongo_client(settings) as yielded_client:
        assert yielded_client is client
        assert not client.closed

    assert client.closed


def test_mongo_client_context_closes_after_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        closed = False

        def close(self) -> None:
            self.closed = True

    client = FakeClient()
    monkeypatch.setattr(mongo, "create_mongo_client", lambda _settings: client)
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse",
        devices_collection="devices",
        alerts_collection="alerts",
    )

    with pytest.raises(RuntimeError), mongo.mongo_client(settings) as yielded_client:
        assert yielded_client is client
        raise RuntimeError("consumer failure")

    assert client.closed


def test_init_mongo_initializes_indexes_before_closing_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="devices_test",
        alerts_collection="alerts_test",
    )
    client = object()
    database = object()
    calls: list[tuple[str, object, object]] = []

    class ClientContext:
        def __enter__(self) -> object:
            return client

        def __exit__(self, *_args: object) -> None:
            calls.append(("closed", client, database))

    monkeypatch.setattr(init_mongo, "get_settings", lambda: settings)
    monkeypatch.setattr(
        init_mongo, "mongo_client", lambda _settings: ClientContext()
    )
    monkeypatch.setattr(
        init_mongo,
        "get_database",
        lambda got_client, got_settings: (
            calls.append(("database", got_client, got_settings)) or database
        ),
    )
    monkeypatch.setattr(
        init_mongo,
        "ensure_indexes",
        lambda got_database, got_settings: calls.append(
            ("indexes", got_database, got_settings)
        ),
    )

    init_mongo.main()

    assert calls == [
        ("database", client, settings),
        ("indexes", database, settings),
        ("closed", client, database),
    ]
