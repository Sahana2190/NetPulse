from collections.abc import Iterator
from contextlib import contextmanager

from pymongo import MongoClient
from pymongo.database import Database

from app.config import Settings, get_settings


def create_mongo_client(settings: Settings | None = None) -> MongoClient:
    config = settings or get_settings()
    return MongoClient(config.mongodb_uri)


def get_database(
    client: MongoClient, settings: Settings | None = None
) -> Database:
    config = settings or get_settings()
    return client[config.mongodb_db_name]


@contextmanager
def mongo_client(settings: Settings | None = None) -> Iterator[MongoClient]:
    client = create_mongo_client(settings)
    try:
        yield client
    finally:
        client.close()
