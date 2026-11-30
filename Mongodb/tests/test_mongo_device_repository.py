from typing import Any

import pytest
from pymongo.errors import DuplicateKeyError

from app.config import Settings
from app.models import AlertResponse, DeviceResponse
from app.repositories.mongo_device_repository import MongoDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError


class FakeResult:
    def __init__(self, matched_count: int) -> None:
        self.matched_count = matched_count
        self.deleted_count = matched_count


class FakeCollection:
    def __init__(self, unique_device_id: bool = False) -> None:
        self.documents: list[dict[str, Any]] = []
        self.next_id = 0
        self.unique_device_id = unique_device_id

    def insert_one(self, document: dict[str, Any]) -> None:
        if self.unique_device_id and any(
            saved.get("device_id") == document.get("device_id")
            for saved in self.documents
        ):
            raise DuplicateKeyError("duplicate device_id")
        self.next_id += 1
        document["_id"] = self.next_id
        self.documents.append(dict(document))

    def find(
        self, _query: dict[str, object], _projection: dict[str, bool]
    ) -> list[dict[str, Any]]:
        return [dict(document) for document in self.documents]

    def find_one(
        self,
        query: dict[str, object],
        _projection: dict[str, bool],
    ) -> dict[str, Any] | None:
        return next(
            (
                dict(document)
                for document in self.documents
                if all(document.get(key) == value for key, value in query.items())
            ),
            None,
        )

    def update_one(
        self, query: dict[str, object], update: dict[str, dict[str, object]]
    ) -> FakeResult:
        for document in self.documents:
            if all(document.get(key) == value for key, value in query.items()):
                document.update(update["$set"])
                return FakeResult(1)
        return FakeResult(0)

    def delete_one(self, query: dict[str, object]) -> FakeResult:
        for document in self.documents:
            if all(document.get(key) == value for key, value in query.items()):
                self.documents.remove(document)
                return FakeResult(1)
        return FakeResult(0)


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        unique = name == "devices_test"
        return self.collections.setdefault(name, FakeCollection(unique))


def make_repository() -> MongoDeviceRepository:
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="netpulse_test",
        devices_collection="devices_test",
        alerts_collection="alerts_test",
    )
    return MongoDeviceRepository(FakeDatabase(), settings)


def make_device() -> DeviceResponse:
    return DeviceResponse(
        device_id="device-1",
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.10",
        status="online",
    )


def test_mongo_repository_device_operations_strip_mongo_id() -> None:
    repository = make_repository()
    device = make_device()

    added = repository.add_device(device)
    found = repository.get_device(device.device_id)
    listed = repository.list_devices()

    assert added == device
    assert found == device
    assert listed == [device]
    assert "_id" not in added.model_dump()


def test_duplicate_device_id_raises_domain_error() -> None:
    repository = make_repository()
    device = make_device()

    repository.add_device(device)
    with pytest.raises(DeviceAlreadyExistsError):
        repository.add_device(device)


def test_update_status_returns_updated_device_and_missing_returns_none() -> None:
    repository = make_repository()
    device = repository.add_device(make_device())

    assert repository.update_status(device.device_id, "offline").status == "offline"
    assert repository.update_status("missing", "offline") is None


def test_delete_device_returns_whether_device_existed() -> None:
    repository = make_repository()
    device = repository.add_device(make_device())

    assert repository.delete_device(device.device_id) is True
    assert repository.delete_device(device.device_id) is False


def test_alert_operations_strip_mongo_id() -> None:
    repository = make_repository()
    alert = AlertResponse(device_id="device-1", message="Went offline")

    assert repository.save_alert(alert) == alert
    assert repository.list_alerts() == [alert]
    assert "_id" not in repository.list_alerts()[0].model_dump()
