import pytest

from app.models import AlertResponse, DeviceResponse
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


def test_repository_returns_isolated_device_and_alert_copies() -> None:
    repository = InMemoryDeviceRepository()
    device = make_device()

    added_device = repository.add_device(device)
    fetched_device = repository.get_device(device.device_id)
    listed_device = repository.list_devices()[0]

    assert added_device is not device
    assert fetched_device is not added_device
    assert listed_device is not fetched_device

    alert = AlertResponse(device_id=device.device_id, message="Device went offline")
    saved_alert = repository.save_alert(alert)
    saved_alert.message = "changed"
    listed_alert = repository.list_alerts()[0]
    listed_alert.message = "also changed"

    assert saved_alert is not alert
    assert repository.list_alerts()[0].message == alert.message


def test_repository_instances_do_not_share_storage() -> None:
    first_repository = InMemoryDeviceRepository()
    second_repository = InMemoryDeviceRepository()
    device = make_device()

    first_repository.add_device(device)
    first_repository.save_alert(
        AlertResponse(device_id=device.device_id, message="Device went offline")
    )

    assert second_repository.list_devices() == []
    assert second_repository.list_alerts() == []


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

    with pytest.raises(DeviceNotFoundError):
        service.delete_device("missing")


def test_delete_device(
    device_context: tuple[InMemoryDeviceRepository, DeviceService],
) -> None:
    repository, service = device_context
    device = service.register(make_device())

    service.delete_device(device.device_id)

    assert repository.list_devices() == []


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
