from app import events
from app.models import DeviceResponse, StatusUpdate
from app.repositories.device_repository import DeviceRepository


class DeviceAlreadyExistsError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass


class DeviceService:
    def __init__(self, repository: DeviceRepository) -> None:
        self._repository = repository

    def register(self, device: DeviceResponse) -> DeviceResponse:
        if self._repository.get_device(device.device_id) is not None:
            raise DeviceAlreadyExistsError(f"Device {device.device_id} already exists")
        return self._repository.add_device(device)

    def list(self) -> list[DeviceResponse]:
        return self._repository.list_devices()

    def get(self, device_id: str) -> DeviceResponse:
        device = self._repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(f"Device {device_id} was not found")
        return device

    def update_status(self, device_id: str, update: StatusUpdate) -> DeviceResponse:
        current_device = self.get(device_id)
        updated_device = self._repository.update_status(device_id, update)
        if updated_device is None:
            raise DeviceNotFoundError(f"Device {device_id} was not found")

        if current_device.status == "online" and updated_device.status == "offline":
            events.create_offline_alert(self._repository, device_id)
        return updated_device