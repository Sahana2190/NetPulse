import pytest
from datetime import datetime, timezone
from pydantic import ValidationError

from app.models import AlertResponse, DeviceCreate, DeviceResponse, StatusUpdate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def repository() -> InMemoryDeviceRepository:
    return InMemoryDeviceRepository()


@pytest.fixture
def service(repository: InMemoryDeviceRepository) -> DeviceService:
    return DeviceService(repository)


def test_register_list_get_and_update(service: DeviceService) -> None:
    device = DeviceResponse(
        device_id="RTR-101",
        name="RTR-101",
        device_type="router",
        ip_address="192.0.2.1",
    )

    assert service.register(device) == device
    assert service.list() == [device]
    assert service.get(device.device_id) == device
    assert service.update_status(
        device.device_id, StatusUpdate(status="offline")
    ).status == "offline"


def test_duplicate_id_raises(service: DeviceService) -> None:
    device = DeviceResponse(
        device_id="2fc8b93a-65c2-42f3-969f-fdd04c215c4e",
        name="RTR-101",
        device_type="router",
        ip_address="192.0.2.1",
    )

    service.register(device)

    with pytest.raises(DeviceAlreadyExistsError):
        service.register(device)


def test_missing_device_raises(service: DeviceService) -> None:
    with pytest.raises(DeviceNotFoundError):
        service.get("missing-device")


def test_online_to_offline_transition_creates_one_alert(
    service: DeviceService,
    repository: InMemoryDeviceRepository,
) -> None:
    device = DeviceResponse(
        device_id="2fc8b93a-65c2-42f6-969f-fdd04c215c4e",
        name="RTR-101",
        device_type="router",
        ip_address="192.0.2.101",
        status="online",
    )

    service.register(device)
    service.update_status(device.device_id, StatusUpdate(status="offline"))

    alerts = repository.list_alerts()
    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert alerts[0].message == "Device went offline"


def test_repeated_offline_still_has_one_alert(
    service: DeviceService,
    repository: InMemoryDeviceRepository,
) -> None:
    device = DeviceResponse(
        device_id="RTR-102",
        name="RTR-102",
        device_type="router",
        ip_address="192.0.2.102",
        status="online",
    )

    service.register(device)
    service.update_status(device.device_id, StatusUpdate(status="offline"))
    service.update_status(device.device_id, StatusUpdate(status="offline"))

    assert len(repository.list_alerts()) == 1


def test_repository_returns_copies() -> None:
    repository = InMemoryDeviceRepository()
    device = DeviceResponse(
        device_id="2fc8b93a-65c2-42f3-969f-fdd04c215c4e",
        name="router",
        device_type="router",
        ip_address="192.0.2.1",
    )

    repository.add_device(device)
    device.name = "changed"

    assert repository.get_device(device.device_id).name == "router"


def test_repository_instances_are_isolated() -> None:
    first = InMemoryDeviceRepository()
    second = InMemoryDeviceRepository()
    device = DeviceResponse(
        device_id="2fc8b93a-65c2-42f3-969f-fdd04c215c4e",
        name="router",
        device_type="router",
        ip_address="192.0.2.1",
    )

    first.add_device(device)

    assert first.list_devices() == [device]
    assert second.list_devices() == []


def test_alert_list_returns_copies() -> None:
    repository = InMemoryDeviceRepository()
    alert = AlertResponse(
        device_id="2fc8b93a-65c2-42f3-969f-fdd04c215c4e",
        message="Device went offline",
        timestamp=datetime.now(timezone.utc),
    )

    repository.save_alert(alert)
    alert.message = "changed"
    listed = repository.list_alerts()
    listed[0].message = "changed after list"

    assert repository.list_alerts()[0].message == "Device went offline"


def test_initial_offline_registration_creates_no_alert(
    service: DeviceService,
    repository: InMemoryDeviceRepository,
) -> None:
    device = DeviceResponse(
        device_id="734ce183-0321-4c10-a349-b905b4ad5994",
        name="RTR-202",
        device_type="router",
        ip_address="192.0.2.202",
        status="offline",
    )

    service.register(device)

    assert repository.list_alerts() == []


def test_ipv6_address_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DeviceCreate(
            device_id="RTR-203",
            name="router",
            device_type="router",
            ip_address="2001:db8::1",
        )


def test_openapi_contract() -> None:
    from app.main import app

    schema = app.openapi()
    endpoint_count = sum(len(methods) for methods in schema["paths"].values())

    assert endpoint_count == 6
    assert "409" in schema["paths"]["/devices"]["post"]["responses"]
    assert "404" in schema["paths"]["/devices/{device_id}"]["get"]["responses"]
    assert "404" in schema["paths"]["/devices/{device_id}/status"]["patch"]["responses"]
    assert schema["components"]["schemas"]["DeviceCreate"]["examples"][0]["device_id"] == "RTR-101"
    assert schema["components"]["schemas"]["StatusUpdate"]["examples"][0]["status"] == "offline"
