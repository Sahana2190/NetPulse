from datetime import datetime, timezone

import pytest
from starlette.requests import Request
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.dependencies import get_device_repository, get_device_service
from app.models import AlertResponse, DeviceResponse, StatusUpdate
from app.repositories.mysql_device_repository import MySqlDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError


@pytest.fixture
def repository():
	engine = create_engine("sqlite://", poolclass=StaticPool)
	Base.metadata.create_all(engine)
	with Session(engine) as session:
		yield MySqlDeviceRepository(session)
	engine.dispose()


def make_device(device_id: str = "RTR-301") -> DeviceResponse:
	return DeviceResponse(
		device_id=device_id,
		name="Branch router",
		device_type="router",
		ip_address="192.0.2.31",
	)


def test_mysql_repository_implements_device_and_alert_methods(repository) -> None:
	device = make_device()

	created = repository.add_device(device)
	assert created == device
	assert repository.list_devices() == [device]
	assert repository.get_device(device.device_id) == device
	assert repository.get_device("missing") is None

	created.name = "changed outside repository"
	assert repository.get_device(device.device_id).name == "Branch router"

	updated = repository.update_status(device.device_id, StatusUpdate(status="offline"))
	assert updated is not None
	assert updated.status == "offline"
	assert repository.update_status("missing", "offline") is None

	alert = AlertResponse(
		device_id=device.device_id,
		message="Device went offline",
		timestamp=datetime.now(timezone.utc),
	)
	saved = repository.save_alert(alert)
	assert saved == alert
	assert repository.list_alerts() == [alert]

	saved.message = "changed outside repository"
	assert repository.list_alerts() == [alert]


def test_duplicate_integrity_error_is_translated_and_rolled_back(
	repository, monkeypatch
) -> None:
	def fail_commit() -> None:
		raise IntegrityError("INSERT", {}, RuntimeError("duplicate key"))

	monkeypatch.setattr(repository._session, "commit", fail_commit)

	with pytest.raises(DeviceAlreadyExistsError):
		repository.add_device(make_device())

	assert not repository._session.in_transaction()


def test_mysql_mode_uses_request_session_dependency(repository) -> None:
	from app.main import app

	previous_mode = app.state.repository_mode
	app.state.repository_mode = "mysql"
	try:
		request = Request({"type": "http", "app": app})
		selected_repository = get_device_repository(request, repository._session)
		service = get_device_service(selected_repository)

		device = make_device("RTR-302")
		service.register(device)
		with pytest.raises(DeviceAlreadyExistsError):
			service.register(device)

		service.update_status(device.device_id, StatusUpdate(status="offline"))
		service.update_status(device.device_id, StatusUpdate(status="offline"))

		assert repository.get_device(device.device_id).status == "offline"
		alerts = repository.list_alerts()
		assert len(alerts) == 1
		assert alerts[0].device_id == device.device_id
		assert alerts[0].message == "Device went offline"
	finally:
		app.state.repository_mode = previous_mode
