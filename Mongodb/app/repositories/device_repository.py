from app.models import AlertResponse, DeviceResponse, DeviceStatus


class InMemoryDeviceRepository:
    def __init__(self) -> None:
        self._devices: dict[str, DeviceResponse] = {}
        self._alerts: list[AlertResponse] = []

    def add_device(self, device: DeviceResponse) -> DeviceResponse:
        if device.device_id in self._devices:
            raise KeyError(device.device_id)
        self._devices[device.device_id] = device.model_copy(deep=True)
        return self._copy_device(self._devices[device.device_id])

    def list_devices(self) -> list[DeviceResponse]:
        return [self._copy_device(device) for device in self._devices.values()]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        device = self._devices.get(device_id)
        return self._copy_device(device) if device is not None else None

    def update_status(
        self, device_id: str, status: DeviceStatus
    ) -> DeviceResponse | None:
        device = self._devices.get(device_id)
        if device is None:
            return None

        updated = device.model_copy(update={"status": status}, deep=True)
        self._devices[device_id] = updated
        return self._copy_device(updated)

    def save_alert(self, alert: AlertResponse) -> AlertResponse:
        saved = alert.model_copy(deep=True)
        self._alerts.append(saved)
        return saved.model_copy(deep=True)

    def list_alerts(self) -> list[AlertResponse]:
        return [alert.model_copy(deep=True) for alert in self._alerts]

    def delete_device(self, device_id: str) -> bool:
        return self._devices.pop(device_id, None) is not None

    @staticmethod
    def _copy_device(device: DeviceResponse) -> DeviceResponse:
        return device.model_copy(deep=True)
