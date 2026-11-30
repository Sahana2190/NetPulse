from datetime import datetime, timezone
from typing import Mapping

from pymongo import ASCENDING
from pymongo.database import Database

from app.config import Settings, get_settings
from app.models import AlertResponse, DeviceResponse


def device_to_document(device: DeviceResponse) -> dict[str, object]:
    return device.model_dump(mode="python")


def device_from_document(document: Mapping[str, object]) -> DeviceResponse:
    data = dict(document)
    data.pop("_id", None)
    return DeviceResponse.model_validate(data)


def alert_to_document(alert: AlertResponse) -> dict[str, object]:
    return alert.model_dump(mode="python")


def alert_from_document(document: Mapping[str, object]) -> AlertResponse:
    data = dict(document)
    data.pop("_id", None)
    timestamp = data.get("timestamp")
    if isinstance(timestamp, datetime):
        if timestamp.tzinfo is None:
            data["timestamp"] = timestamp.replace(tzinfo=timezone.utc)
        else:
            data["timestamp"] = timestamp.astimezone(timezone.utc)
    return AlertResponse.model_validate(data)


def ensure_indexes(
    db: Database, settings: Settings | None = None
) -> None:
    config = settings or get_settings()
    db[config.devices_collection].create_index(
        [("device_id", ASCENDING)],
        unique=True,
        name="devices_device_id_unique",
    )
    db[config.alerts_collection].create_index(
        [("device_id", ASCENDING), ("timestamp", ASCENDING)],
        name="alerts_device_id_timestamp",
    )
