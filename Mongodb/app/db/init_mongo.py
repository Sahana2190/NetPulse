from app.config import get_settings
from app.db.collections import ensure_indexes
from app.db.mongo import get_database, mongo_client


def main() -> None:
    settings = get_settings()
    with mongo_client(settings) as client:
        database = get_database(client, settings)
        ensure_indexes(database, settings)
    print(
        f"MongoDB initialized: database={settings.mongodb_db_name}, "
        f"devices={settings.devices_collection}, alerts={settings.alerts_collection}"
    )


if __name__ == "__main__":
    main()
