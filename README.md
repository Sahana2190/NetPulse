# NetPulse

A small FastAPI modular monolith for managing devices and offline alerts. Device
and alert data are held in memory and reset when the application restarts.

Install dependencies with `python -m pip install -r requirements.txt`, then
start the API from the project root:

```bash
uvicorn app.main:app --reload
```

API documentation: http://127.0.0.1:8000/docs

## Prepare MongoDB collections and indexes

MongoDB initialization is separate from the in-memory API startup. Configure
the connection with environment variables or a local `.env` based on
`.env.example`. For Mongo-backed requests, set `REPOSITORY_BACKEND=mongodb`
and run the initializer before starting the API:

```bash
python -m app.db.init_mongo
REPOSITORY_BACKEND=mongodb uvicorn app.main:app --reload
```

Set `REPOSITORY_BACKEND=memory` (the default) to use the in-memory repository,
which requires no MongoDB server. The Mongo backend initializes its indexes
before serving and closes its client on application shutdown.

With `REPOSITORY_BACKEND=mongodb` set in `.env`, the API can also be started
without an inline environment assignment:

```bash
python -m app.db.init_mongo
uvicorn app.main:app --reload
```

The initializer creates the configured collections and indexes. Verify them
with `mongosh` (replace the database name if `MONGODB_DB_NAME` is customized):

```javascript
use netpulse
show collections
db.devices.getIndexes()
db.alerts.getIndexes()
```

Confirm `devices_device_id_unique` has `unique: true` and keys `{ device_id: 1 }`.
The alerts index is named `alerts_device_id_timestamp` and covers
`{ device_id: 1, timestamp: -1 }`.
