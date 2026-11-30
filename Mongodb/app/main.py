from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.db.collections import ensure_indexes
from app.db.mongo import create_mongo_client, get_database
from app.repositories.device_repository import InMemoryDeviceRepository
from app.repositories.mongo_device_repository import MongoDeviceRepository
from app.repositories.protocol import DeviceRepository
from app.routes.devices import router as devices_router, system_router
from app.services.device_service import DeviceService


def create_app(
    settings: Settings | None = None,
    repository: DeviceRepository | None = None,
) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if repository is not None:
            application.state.device_service = DeviceService(repository)
            yield
            return

        if config.repository_backend == "memory":
            selected_repository: DeviceRepository = InMemoryDeviceRepository()
            application.state.device_service = DeviceService(selected_repository)
            yield
            return

        if config.repository_backend != "mongodb":
            raise ValueError(
                f"Unsupported repository backend: {config.repository_backend}"
            )

        client = create_mongo_client(config)
        try:
            database = get_database(client, config)
            ensure_indexes(database, config)
            selected_repository = MongoDeviceRepository(database, config)
            application.state.device_service = DeviceService(selected_repository)
            yield
        finally:
            client.close()

    application = FastAPI(title="NetPulse Device API", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(devices_router)
    application.include_router(system_router)
    return application


app = create_app()
