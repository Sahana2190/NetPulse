import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    mongodb_uri: str
    mongodb_db_name: str
    devices_collection: str
    alerts_collection: str
    repository_backend: str = "memory"


def get_settings() -> Settings:
    load_dotenv()
    return Settings(
        mongodb_uri=os.getenv("MONGODB_URI", "mongodb://localhost:27017"),
        mongodb_db_name=os.getenv("MONGODB_DB_NAME", "netpulse"),
        devices_collection=os.getenv("DEVICES_COLLECTION", "devices"),
        alerts_collection=os.getenv("ALERTS_COLLECTION", "alerts"),
        repository_backend=os.getenv("REPOSITORY_BACKEND", "memory"),
    )
