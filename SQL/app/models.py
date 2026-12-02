import ipaddress
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DeviceCreate(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "device_id": "RTR-101",
                    "name": "Branch Router",
                    "device_type": "router",
                    "ip_address": "192.168.10.1",
                    "status": "online",
                }
            ]
        }
    }

    device_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    device_type: Literal["router", "switch", "server"]
    ip_address: str
    status: Literal["online", "offline"] = "online"
    location: str | None = None

    @field_validator("ip_address")
    @classmethod
    def validate_ipv4(cls, value: str) -> str:
        try:
            return str(ipaddress.IPv4Address(value))
        except ValueError as exc:
            raise ValueError("ip_address must be a valid IPv4 address") from exc


class DeviceResponse(DeviceCreate):
    pass


class StatusUpdate(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [{"status": "offline"}, {"status": "online"}]
        }
    }

    status: Literal["online", "offline"]


class AlertResponse(BaseModel):
    device_id: str
    message: str
    timestamp: datetime


class HealthResponse(BaseModel):
    status: Literal["ok"]