import pytest

from app.models import DeviceResponse
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def device_context() -> tuple[InMemoryDeviceRepository, DeviceService]:
    repository = InMemoryDeviceRepository()
    return repository, DeviceService(repository)


def make_device(
    device_id: str = "device-1",
    status: str = "online",
) -> DeviceResponse:
    return DeviceResponse(
        device_id=device_id,
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
        status=status,
    )


def test_registration(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = device_context

    device = service.register(make_device())

    assert device.device_id == "device-1"
    assert service.get(device.device_id) == device
    assert service.list() == [device]


def test_duplicate_registration_raises_error(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = device_context
    device = make_device()
    service.register(device)

    with pytest.raises(DeviceAlreadyExistsError):
        service.register(device)


def test_missing_device_raises_error(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = device_context

    with pytest.raises(DeviceNotFoundError):
        service.get("missing")

    with pytest.raises(DeviceNotFoundError):
        service.update_status("missing", "offline")


def test_initial_offline_registration_does_not_create_alert(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = device_context
    device = make_device(status="offline")

    service.register(device)

    assert repository.list_alerts() == []


def test_online_to_offline_transition_creates_one_alert(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = device_context
    device = service.register(make_device())

    updated = service.update_status(device.device_id, "offline")
    alerts = repository.list_alerts()

    assert updated.status == "offline"
    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert alerts[0].message == f"Device {device.device_id} went offline."
    assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_repeated_offline_update_does_not_create_another_alert(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = device_context
    device = service.register(make_device())
    service.update_status(device.device_id, "offline")

    service.update_status(device.device_id, "offline")

    assert len(repository.list_alerts()) == 1
