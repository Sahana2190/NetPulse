from pydantic import BaseModel, ConfigDict


class DeviceNodeCreate(BaseModel):
    hostname: str
    ip_address: str


class AlertEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    severity: str
    message: str


class DeviceNodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hostname: str
    ip_address: str
    status: str


class DeviceNodeWithAlerts(DeviceNodeRead):
    alerts: list[AlertEventRead]


class DeviceNodeStatusUpdate(BaseModel):
    status: str