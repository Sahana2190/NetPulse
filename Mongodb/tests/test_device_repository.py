from app.models import AlertResponse, DeviceResponse
from app.repositories.device_repository import InMemoryDeviceRepository


def make_device() -> DeviceResponse:
    return DeviceResponse(
        device_id="device-1",
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
    )


def test_device_storage_is_instance_local_and_available_across_calls() -> None:
    repository = InMemoryDeviceRepository()
    other_repository = InMemoryDeviceRepository()
    device = make_device()

    repository.add_device(device)

    assert repository.get_device(device.device_id) == device
    assert repository.list_devices() == [device]
    assert other_repository.get_device(device.device_id) is None


def test_device_mutations_do_not_mutate_stored_data() -> None:
    repository = InMemoryDeviceRepository()
    original = make_device()

    added = repository.add_device(original)
    original.name = "changed input"
    added.name = "changed add result"

    fetched = repository.get_device(original.device_id)
    assert fetched is not None
    fetched.name = "changed fetched result"

    listed = repository.list_devices()
    listed[0].name = "changed listed result"

    assert repository.get_device(original.device_id).name == "edge-router"


def test_update_status_returns_a_copy_and_preserves_storage() -> None:
    repository = InMemoryDeviceRepository()
    device = repository.add_device(make_device())

    updated = repository.update_status(device.device_id, "offline")
    assert updated is not None
    assert updated.status == "offline"
    updated.name = "changed update result"

    assert repository.get_device(device.device_id).status == "offline"
    assert repository.get_device(device.device_id).name == "edge-router"
    assert repository.update_status("missing", "offline") is None


def test_alert_storage_and_results_are_copied() -> None:
    repository = InMemoryDeviceRepository()
    alert = AlertResponse(device_id="device-1", message="Went offline")

    saved = repository.save_alert(alert)
    alert.message = "changed input"
    saved.message = "changed save result"

    listed = repository.list_alerts()
    listed[0].message = "changed list result"

    assert repository.list_alerts()[0].message == "Went offline"
