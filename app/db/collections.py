from datetime import datetime, timezone
from typing import Any, Mapping

from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from app.config import Settings, get_settings
from app.models import AlertResponse, DeviceResponse


def device_to_document(device: DeviceResponse) -> dict[str, Any]:
    return device.model_dump()


def device_from_document(document: Mapping[str, Any]) -> DeviceResponse:
    return DeviceResponse.model_validate(
        {
            "device_id": document["device_id"],
            "name": document["name"],
            "device_type": document["device_type"],
            "ip_address": document["ip_address"],
            "status": document["status"],
            "location": document.get("location"),
        }
    )


def alert_to_document(alert: AlertResponse) -> dict[str, Any]:
    return alert.model_dump()


def alert_from_document(document: Mapping[str, Any]) -> AlertResponse:
    timestamp = document["timestamp"]
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    return AlertResponse.model_validate(
        {
            "device_id": document["device_id"],
            "message": document["message"],
            "timestamp": timestamp,
        }
    )


def ensure_indexes(db: Database, settings: Settings | None = None) -> None:
    config = settings or get_settings()
    db[config.devices_collection].create_index(
        [("device_id", ASCENDING)],
        unique=True,
        name="devices_device_id_unique",
    )
    db[config.alerts_collection].create_index(
        [("device_id", ASCENDING), ("timestamp", DESCENDING)],
        name="alerts_device_id_timestamp",
    )
