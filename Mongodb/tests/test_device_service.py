import pytest

from app.models import DeviceCreate, DeviceResponse
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def service_context() -> tuple[InMemoryDeviceRepository, DeviceService]:
    repository = InMemoryDeviceRepository()
    return repository, DeviceService(repository)


def make_device(
    device_id: str = "device-1", status: str = "online"
) -> DeviceResponse:
    return DeviceResponse(
        device_id=device_id,
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
        status=status,
    )


def test_register_and_get_device(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = service_context

    created = service.register(make_device())

    assert service.get(created.device_id) == created
    assert service.list() == [created]


def test_duplicate_registration_raises_error(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = service_context
    device = make_device()
    service.register(device)

    with pytest.raises(DeviceAlreadyExistsError):
        service.register(device)


def test_online_to_offline_transition_creates_alert(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = service_context
    device = service.register(make_device())

    service.update_status(device.device_id, "offline")
    alerts = repository.list_alerts()

    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert alerts[0].message == f"Device {device.device_id} went offline."
    assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_repeated_offline_update_keeps_one_alert(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = service_context
    device = service.register(make_device())

    service.update_status(device.device_id, "offline")
    service.update_status(device.device_id, "offline")

    assert len(repository.list_alerts()) == 1


def test_initial_offline_registration_does_not_create_alert(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = service_context

    device = service.register(make_device(status="offline"))

    assert device.status == "offline"
    assert repository.list_alerts() == []


def test_missing_device_raises_not_found(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    _, service = service_context

    with pytest.raises(DeviceNotFoundError):
        service.get("missing")

    with pytest.raises(DeviceNotFoundError):
        service.delete_device("missing")


def test_delete_device(
    service_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = service_context
    device = service.register(make_device())

    service.delete_device(device.device_id)

    assert repository.list_devices() == []


def test_invalid_ip_address_is_rejected() -> None:
    with pytest.raises(ValueError, match="valid IPv4"):
        DeviceCreate(
            name="invalid",
            device_type="router",
            ip_address="not-an-ip",
        )
