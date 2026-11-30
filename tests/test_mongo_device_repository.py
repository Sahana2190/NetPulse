import asyncio
from unittest.mock import MagicMock

import pytest
from pymongo.errors import DuplicateKeyError

from app.config import Settings
from app import main
from app.models import AlertResponse, DeviceResponse
from app.repositories.device_repository import InMemoryDeviceRepository
from app.repositories.mongo_device_repository import MongoDeviceRepository
from app.services.device_service import DeviceService
from app.services.errors import DeviceAlreadyExistsError


@pytest.fixture
def settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="network_devices",
        alerts_collection="device_alerts",
    )


@pytest.fixture
def repository(
    settings: Settings,
) -> tuple[MongoDeviceRepository, MagicMock, MagicMock]:
    database = MagicMock()
    devices = MagicMock()
    alerts = MagicMock()
    database.__getitem__.side_effect = {
        settings.devices_collection: devices,
        settings.alerts_collection: alerts,
    }.__getitem__
    return MongoDeviceRepository(database, settings), devices, alerts


def make_device() -> DeviceResponse:
    return DeviceResponse(
        device_id="device-1",
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
    )


def test_add_device_translates_duplicate_key_error(
    repository: tuple[MongoDeviceRepository, MagicMock, MagicMock],
) -> None:
    mongo_repository, devices, _ = repository
    devices.insert_one.side_effect = DuplicateKeyError("duplicate")

    with pytest.raises(DeviceAlreadyExistsError, match="device-1"):
        mongo_repository.add_device(make_device())


def test_device_reads_strip_mongo_id(
    repository: tuple[MongoDeviceRepository, MagicMock, MagicMock],
) -> None:
    mongo_repository, devices, _ = repository
    document = {
        "_id": object(),
        **make_device().model_dump(),
    }
    devices.find_one.return_value = document
    devices.find.return_value = [document]

    assert mongo_repository.get_device("device-1") == make_device()
    assert mongo_repository.list_devices() == [make_device()]


def test_update_status_returns_domain_model_without_mongo_id(
    repository: tuple[MongoDeviceRepository, MagicMock, MagicMock],
) -> None:
    mongo_repository, devices, _ = repository
    updated = make_device().model_dump()
    updated["status"] = "offline"
    devices.find_one_and_update.return_value = {"_id": object(), **updated}

    result = mongo_repository.update_status("device-1", "offline")

    assert result is not None
    assert result.status == "offline"
    assert result.model_dump() == updated


def test_delete_device(
    repository: tuple[MongoDeviceRepository, MagicMock, MagicMock],
) -> None:
    mongo_repository, devices, _ = repository
    devices.delete_one.return_value.deleted_count = 1

    assert mongo_repository.delete_device("device-1") is True
    devices.delete_one.assert_called_once_with({"device_id": "device-1"})


def test_alert_methods_round_trip_models_without_mongo_id(
    repository: tuple[MongoDeviceRepository, MagicMock, MagicMock],
) -> None:
    mongo_repository, _, alerts = repository
    alert = AlertResponse(device_id="device-1", message="Device went offline.")
    alerts.find.return_value.sort.return_value = [
        {"_id": object(), **alert.model_dump()}
    ]

    saved = mongo_repository.save_alert(alert)
    listed = mongo_repository.list_alerts()

    assert saved == alert
    assert listed == [alert]
    assert "_id" not in alerts.insert_one.call_args.args[0]


def test_app_defaults_to_in_memory_repository() -> None:
    application = main.create_app(
        Settings("mongodb://localhost:27017", "netpulse", "devices", "alerts")
    )

    async def run_lifespan() -> None:
        async with application.router.lifespan_context(application):
            assert isinstance(
                application.state.device_repository, InMemoryDeviceRepository
            )
            assert isinstance(application.state.device_service, DeviceService)

    asyncio.run(run_lifespan())


def test_app_can_select_mongo_repository_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        "mongodb://localhost:27017", "netpulse", "devices", "alerts", "mongodb"
    )
    application = main.create_app(settings)
    client = MagicMock()
    database = MagicMock()
    monkeypatch.setattr(main, "create_mongo_client", lambda config: client)
    monkeypatch.setattr(main, "get_database", lambda actual_client, config: database)
    ensure_indexes = MagicMock()
    monkeypatch.setattr(main, "ensure_indexes", ensure_indexes)

    async def run_lifespan() -> None:
        async with application.router.lifespan_context(application):
            assert isinstance(
                application.state.device_repository, MongoDeviceRepository
            )
            assert isinstance(application.state.device_service, DeviceService)
            ensure_indexes.assert_called_once_with(database, settings)
            client.close.assert_not_called()
        client.close.assert_called_once_with()

    asyncio.run(run_lifespan())
