# NetPulse

A small FastAPI modular monolith for managing devices and offline alerts.
The default repository is in memory; set `REPOSITORY_BACKEND=mongodb` to use
MongoDB.

## Start the API

```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

API documentation is available at http://127.0.0.1:8000/docs.

## Initialize MongoDB indexes

MongoDB configuration is read from `.env` or the process environment. Start
from `.env.example`, update `MONGODB_URI`, and select the MongoDB repository:

```bash
cp .env.example .env
```

Set this in `.env`:

```dotenv
REPOSITORY_BACKEND=mongodb
```

Then initialize indexes and start the API:

```bash
python -m app.db.init_mongo
uvicorn app.main:app --reload
```

The initializer creates the configured collections and indexes before the API
starts. The API also ensures indexes during MongoDB startup. The in-memory
repository remains available for isolated tests and the default configuration.

Verify the database and indexes using `mongosh`:

```javascript
use netpulse
show collections
db.devices.getIndexes()
db.alerts.getIndexes()
```

Replace `netpulse`, `devices`, or `alerts` with the values configured by
`MONGODB_DB_NAME`, `DEVICES_COLLECTION`, or `ALERTS_COLLECTION`. Confirm
`devices_device_id_unique` has `unique: true` and key `{ device_id: 1 }`.
Confirm `alerts_device_id_timestamp` has keys
`{ device_id: 1, timestamp: 1 }`.
