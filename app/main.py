from fastapi import FastAPI

from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.devices import router as devices_router
from app.routes.devices import system_router
from app.services.device_service import DeviceService


def create_app() -> FastAPI:
    application = FastAPI(title="NetPulse Device API")
    repository = InMemoryDeviceRepository()
    application.state.device_repository = repository
    application.state.device_service = DeviceService(repository)
    application.include_router(devices_router)
    application.include_router(system_router)
    return application


app = create_app()
