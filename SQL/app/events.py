from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from app.models import AlertResponse

if TYPE_CHECKING:
    from app.repositories.device_repository import InMemoryDeviceRepository


@dataclass(frozen=True)
class DeviceCreated:
    device_id: str
    name: str


class EventBus:
    def __init__(self) -> None:
        self._device_created_handlers: list[Callable[[DeviceCreated], None]] = []

    def subscribe_device_created(
        self, handler: Callable[[DeviceCreated], None]
    ) -> None:
        self._device_created_handlers.append(handler)

    def publish(self, event: DeviceCreated) -> None:
        for handler in self._device_created_handlers:
            handler(event)


def create_offline_alert(
    repository: InMemoryDeviceRepository, device_id: str
) -> None:
    repository.save_alert(
        AlertResponse(
            device_id=device_id,
            message="Device went offline",
            timestamp=datetime.now(timezone.utc),
        )
    )