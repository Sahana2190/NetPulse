from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.db.collections import (
    alert_from_document,
    alert_to_document,
    device_from_document,
    device_to_document,
)
from app.models import AlertResponse, DeviceResponse, DeviceStatus
from app.services.errors import DeviceAlreadyExistsError


class MongoDeviceRepository:
    def __init__(
        self, database: Database, settings: Settings | None = None
    ) -> None:
        config = settings or get_settings()
        self._devices = database[config.devices_collection]
        self._alerts = database[config.alerts_collection]

    def add_device(self, device: DeviceResponse) -> DeviceResponse:
        document = device_to_document(device)
        try:
            self._devices.insert_one(document)
        except DuplicateKeyError as error:
            raise DeviceAlreadyExistsError(device.device_id) from error
        return device_from_document(document)

    def list_devices(self) -> list[DeviceResponse]:
        return [
            device_from_document(document)
            for document in self._devices.find({}, {"_id": False})
        ]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        document = self._devices.find_one(
            {"device_id": device_id}, {"_id": False}
        )
        return device_from_document(document) if document is not None else None

    def update_status(
        self, device_id: str, status: DeviceStatus
    ) -> DeviceResponse | None:
        result = self._devices.update_one(
            {"device_id": device_id},
            {"$set": {"status": status}},
        )
        if result.matched_count == 0:
            return None
        return self.get_device(device_id)

    def save_alert(self, alert: AlertResponse) -> AlertResponse:
        document = alert_to_document(alert)
        self._alerts.insert_one(document)
        return alert_from_document(document)

    def list_alerts(self) -> list[AlertResponse]:
        return [
            alert_from_document(document)
            for document in self._alerts.find({}, {"_id": False})
        ]

    def delete_device(self, device_id: str) -> bool:
        result = self._devices.delete_one({"device_id": device_id})
        return result.deleted_count > 0
