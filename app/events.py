from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app.models import AlertResponse
from app.repositories.device_repository import InMemoryDeviceRepository


@dataclass(frozen=True)
class DeviceEvent:
    event_type: str
    device_id: str


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[Callable[[DeviceEvent], None]] = []

    def subscribe(self, subscriber: Callable[[DeviceEvent], None]) -> None:
        self._subscribers.append(subscriber)

    def publish(self, event: DeviceEvent) -> None:
        for subscriber in tuple(self._subscribers):
            subscriber(event)


def create_offline_alert(
    repository: InMemoryDeviceRepository, device_id: str
) -> None:
    alert = AlertResponse(
        device_id=device_id,
        message=f"Device {device_id} went offline.",
        timestamp=datetime.now(timezone.utc),
    )
    repository.save_alert(alert)
