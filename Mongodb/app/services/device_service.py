from __future__ import annotations

from app import events
from app.models import AlertResponse, DeviceResponse, DeviceStatus
from app.repositories.protocol import DeviceRepository
from app.services.errors import DeviceAlreadyExistsError, DeviceNotFoundError


class DeviceService:
    def __init__(self, repository: DeviceRepository) -> None:
        self._repository = repository

    def list(self) -> list[DeviceResponse]:
        return self._repository.list_devices()

    def list_alerts(self) -> list[AlertResponse]:
        return self._repository.list_alerts()

    def get(self, device_id: str) -> DeviceResponse:
        device = self._repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(device_id)
        return device

    def register(self, device: DeviceResponse) -> DeviceResponse:
        if self._repository.get_device(device.device_id) is not None:
            raise DeviceAlreadyExistsError(device.device_id)
        try:
            return self._repository.add_device(device)
        except KeyError as error:
            raise DeviceAlreadyExistsError(device.device_id) from error

    def update_status(
        self, device_id: str, status: DeviceStatus
    ) -> DeviceResponse:
        current = self._repository.get_device(device_id)
        if current is None:
            raise DeviceNotFoundError(device_id)

        updated = self._repository.update_status(device_id, status)
        if updated is None:
            raise DeviceNotFoundError(device_id)
        if current.status == "online" and updated.status == "offline":
            events.create_offline_alert(self._repository, device_id)
        return updated

    def delete_device(self, device_id: str) -> None:
        if self._repository.delete_device(device_id) is False:
            raise DeviceNotFoundError(device_id)
