from app.config import Settings
from app.db.collections import ensure_indexes
from app.db.mongo import get_database, mongo_client


def initialize_mongo(settings: Settings | None = None) -> None:
    with mongo_client(settings) as client:
        database = get_database(client, settings)
        ensure_indexes(database, settings)


def main() -> None:
    initialize_mongo()
    print("MongoDB collections and indexes are ready.")


if __name__ == "__main__":
    main()
