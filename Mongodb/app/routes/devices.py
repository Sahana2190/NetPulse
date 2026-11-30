from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.models import (
    AlertResponse,
    DeviceCreate,
    DeviceResponse,
    HealthResponse,
    StatusUpdate,
)
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


router = APIRouter(prefix="/devices", tags=["devices"])
system_router = APIRouter(tags=["system"])


def _service(request: Request) -> DeviceService:
    return request.app.state.device_service


@router.get("", response_model=list[DeviceResponse])
def list_devices(request: Request) -> list[DeviceResponse]:
    return _service(request).list()


@router.post(
    "",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "A device with this ID already exists."}},
)
def create_device(data: DeviceCreate, request: Request) -> DeviceResponse:
    device = DeviceResponse(device_id=str(uuid4()), **data.model_dump())
    try:
        return _service(request).register(device)
    except DeviceAlreadyExistsError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Device already exists"
        ) from error


@router.get(
    "/{device_id}",
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found."}},
)
def get_device(device_id: str, request: Request) -> DeviceResponse:
    try:
        return _service(request).get(device_id)
    except DeviceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        ) from error


@router.delete(
    "/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={404: {"description": "Device not found."}},
)
def delete_device(device_id: str, request: Request) -> Response:
    try:
        _service(request).delete_device(device_id)
    except DeviceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        ) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{device_id}/status",
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found."}},
)
def update_device_status(
    device_id: str, data: StatusUpdate, request: Request
) -> DeviceResponse:
    try:
        return _service(request).update_status(device_id, data.status)
    except DeviceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        ) from error


@system_router.get("/alerts", response_model=list[AlertResponse])
def list_alerts(request: Request) -> list[AlertResponse]:
    return _service(request).list_alerts()


@system_router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")
