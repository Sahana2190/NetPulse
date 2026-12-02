from typing import Protocol

from app.models import AlertResponse, DeviceResponse, StatusUpdate


class DeviceRepository(Protocol):
    def add_device(self, device: DeviceResponse) -> DeviceResponse: ...

    def list_devices(self) -> list[DeviceResponse]: ...

    def get_device(self, device_id: str) -> DeviceResponse | None: ...

    def update_status(
        self, device_id: str, status: StatusUpdate | str
    ) -> DeviceResponse | None: ...

    def save_alert(self, alert: AlertResponse) -> AlertResponse: ...

    def list_alerts(self) -> list[AlertResponse]: ...


class InMemoryDeviceRepository:
    def __init__(self) -> None:
        self._devices: dict[str, DeviceResponse] = {}
        self._alerts: list[AlertResponse] = []

    def add_device(self, device: DeviceResponse) -> DeviceResponse:
        stored = device.model_copy(deep=True)
        self._devices[stored.device_id] = stored
        return stored.model_copy(deep=True)

    def list_devices(self) -> list[DeviceResponse]:
        return [device.model_copy(deep=True) for device in self._devices.values()]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        device = self._devices.get(device_id)
        return device.model_copy(deep=True) if device is not None else None

    def update_status(
        self, device_id: str, status: StatusUpdate | str
    ) -> DeviceResponse | None:
        device = self._devices.get(device_id)
        if device is None:
            return None

        update = status if isinstance(status, StatusUpdate) else StatusUpdate(status=status)
        updated = device.model_copy(update={"status": update.status}, deep=True)
        self._devices[device_id] = updated
        return updated.model_copy(deep=True)

    def save_alert(self, alert: AlertResponse) -> AlertResponse:
        stored = alert.model_copy(deep=True)
        self._alerts.append(stored)
        return stored.model_copy(deep=True)

    def list_alerts(self) -> list[AlertResponse]:
        return [alert.model_copy(deep=True) for alert in self._alerts]

    def delete_device(self, device_id: str) -> bool:
        return self._devices.pop(device_id, None) is not None
