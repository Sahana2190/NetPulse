from datetime import datetime, timezone

from app.config import Settings
from app.db.collections import (
    alert_from_document,
    alert_to_document,
    device_from_document,
    device_to_document,
    ensure_indexes,
)
from app.models import AlertResponse, DeviceResponse


def make_settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="devices_test",
        alerts_collection="alerts_test",
    )


def test_device_document_round_trip() -> None:
    device = DeviceResponse(
        device_id="device-1",
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.10",
        status="online",
    )

    document = device_to_document(device)

    assert "_id" not in document
    assert device_from_document(document) == device


def test_alert_document_round_trip_normalizes_timestamp_to_utc() -> None:
    timestamp = datetime(2026, 11, 30, 5, 0)
    alert = AlertResponse(
        device_id="device-1",
        message="Device device-1 went offline.",
        timestamp=timestamp.replace(tzinfo=timezone.utc),
    )

    document = alert_to_document(alert)
    restored = alert_from_document(document)

    assert "_id" not in document
    assert restored == alert
    assert restored.timestamp.utcoffset().total_seconds() == 0


def test_alert_document_deserialization_treats_naive_timestamp_as_utc() -> None:
    alert = alert_from_document(
        {
            "device_id": "device-1",
            "message": "Device went offline.",
            "timestamp": datetime(2026, 11, 30, 5, 0),
        }
    )

    assert alert.timestamp.tzinfo == timezone.utc


class FakeCollection:
    def __init__(self) -> None:
        self.indexes: list[tuple[list[tuple[str, int]], dict[str, object]]] = []

    def create_index(
        self, keys: list[tuple[str, int]], **options: object
    ) -> str:
        self.indexes.append((keys, options))
        return str(options["name"])


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


def test_ensure_indexes_creates_expected_idempotent_indexes() -> None:
    db = FakeDatabase()
    settings = make_settings()

    ensure_indexes(db, settings)
    ensure_indexes(db, settings)

    device_indexes = db[settings.devices_collection].indexes
    alert_indexes = db[settings.alerts_collection].indexes
    assert device_indexes[0][0] == [("device_id", 1)]
    assert device_indexes[0][1] == {
        "unique": True,
        "name": "devices_device_id_unique",
    }
    assert alert_indexes[0][0] == [("device_id", 1), ("timestamp", 1)]
    assert alert_indexes[0][1] == {"name": "alerts_device_id_timestamp"}
    assert device_indexes[0] == device_indexes[1]
    assert alert_indexes[0] == alert_indexes[1]
