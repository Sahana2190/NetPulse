from datetime import datetime, timezone
from typing import Any

import pytest

from app.config import Settings
from app.db import init_mongo
from app.db.collections import (
    alert_from_document,
    alert_to_document,
    device_from_document,
    device_to_document,
    ensure_indexes,
)
from app.models import AlertResponse, DeviceResponse


def test_device_document_round_trip_ignores_mongo_id() -> None:
    device = DeviceResponse(
        device_id="device-1",
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
        location="datacenter-a",
    )

    document = device_to_document(device)
    restored = device_from_document({"_id": "mongo-id", **document})

    assert document == device.model_dump()
    assert restored == device


def test_legacy_device_document_defaults_missing_location_to_none() -> None:
    legacy_document = {
        "device_id": "device-1",
        "name": "edge-router",
        "device_type": "router",
        "ip_address": "192.0.2.1",
        "status": "online",
    }

    restored = device_from_document(legacy_document)
    updated_document = device_to_document(restored)

    assert restored.location is None
    assert updated_document["location"] is None


def test_alert_document_round_trip_normalizes_naive_timestamp_to_utc() -> None:
    timestamp = datetime(2026, 11, 30, 4, 0)
    alert = AlertResponse(
        device_id="device-1", message="Device went offline.", timestamp=timestamp
    )

    document = alert_to_document(alert)
    restored = alert_from_document({"_id": "mongo-id", **document})

    assert document == alert.model_dump()
    assert restored.timestamp == timestamp.replace(tzinfo=timezone.utc)
    assert restored.timestamp.utcoffset().total_seconds() == 0


class FakeCollection:
    def __init__(self) -> None:
        self.indexes: list[tuple[list[tuple[str, int]], dict[str, Any]]] = []

    def create_index(
        self, keys: list[tuple[str, int]], **kwargs: Any
    ) -> None:
        self.indexes.append((keys, kwargs))


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


def test_ensure_indexes_sets_device_unique_and_alert_lookup_indexes() -> None:
    database = FakeDatabase()
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="network_devices",
        alerts_collection="device_alerts",
    )

    ensure_indexes(database, settings)  # type: ignore[arg-type]

    device_indexes = database["network_devices"].indexes
    alert_indexes = database["device_alerts"].indexes
    assert device_indexes == [
        (
            [("device_id", 1)],
            {"unique": True, "name": "devices_device_id_unique"},
        )
    ]
    assert alert_indexes == [
        (
            [("device_id", 1), ("timestamp", -1)],
            {"name": "alerts_device_id_timestamp"},
        )
    ]


def test_ensure_indexes_can_be_reverified_idempotently() -> None:
    database = FakeDatabase()
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="network_devices",
        alerts_collection="device_alerts",
    )

    ensure_indexes(database, settings)  # type: ignore[arg-type]
    first_pass = {
        name: list(collection.indexes)
        for name, collection in database.collections.items()
    }
    ensure_indexes(database, settings)  # type: ignore[arg-type]
    second_pass = {
        name: collection.indexes[len(first_pass[name]) :]
        for name, collection in database.collections.items()
    }

    assert second_pass == first_pass


def test_initialize_mongo_uses_database_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="network_devices",
        alerts_collection="device_alerts",
    )
    client = object()
    database = object()
    calls: list[tuple[str, Any]] = []

    class ClientContext:
        def __enter__(self) -> object:
            calls.append(("open", client))
            return client

        def __exit__(self, *args: Any) -> None:
            calls.append(("close", client))

    monkeypatch.setattr(init_mongo, "mongo_client", lambda config: ClientContext())
    monkeypatch.setattr(
        init_mongo,
        "get_database",
        lambda actual_client, config: database
        if actual_client is client and config is settings
        else None,
    )
    monkeypatch.setattr(
        init_mongo,
        "ensure_indexes",
        lambda actual_database, config: calls.append(
            ("indexes", (actual_database, config))
        ),
    )

    init_mongo.initialize_mongo(settings)

    assert calls == [
        ("open", client),
        ("indexes", (database, settings)),
        ("close", client),
    ]
