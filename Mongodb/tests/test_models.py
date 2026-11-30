from datetime import datetime

import pytest
from pydantic import ValidationError

from app.models import AlertResponse, DeviceCreate, DeviceResponse, StatusUpdate


def test_device_models_include_expected_fields_and_defaults() -> None:
    created = DeviceCreate(
        name="edge-router",
        device_type="router",
        ip_address="192.0.2.1",
    )
    response = DeviceResponse(device_id="device-1", **created.model_dump())

    assert created.status == "online"
    assert set(response.model_dump()) == {
        "device_id",
        "name",
        "device_type",
        "ip_address",
        "status",
        "location",
    }
    assert StatusUpdate(status="offline").status == "offline"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("device_type", "firewall"),
        ("status", "unknown"),
        ("ip_address", "2001:db8::1"),
        ("ip_address", "not-an-ip"),
    ],
)
def test_device_create_rejects_invalid_values(field: str, value: str) -> None:
    values = {
        "name": "edge-router",
        "device_type": "router",
        "ip_address": "192.0.2.1",
        field: value,
    }

    with pytest.raises(ValidationError):
        DeviceCreate(**values)


def test_alert_response_has_device_message_and_timestamp() -> None:
    alert = AlertResponse(device_id="device-1", message="Went offline")

    assert alert.device_id == "device-1"
    assert alert.message == "Went offline"
    assert isinstance(alert.timestamp, datetime)
