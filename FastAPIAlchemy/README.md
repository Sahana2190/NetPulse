# FastAPI + SQLAlchemy Async CRUD

An async FastAPI example using SQLAlchemy 2.0 and SQLite by default. It demonstrates transactional onboarding with `flush()`, primary-key and filtered reads, eager loading with `selectinload()`, and atomic status updates and deletes.

For a beginner-friendly explanation of the project, see the [Project Walkthrough](docs/PROJECT_WALKTHROUGH.md).

## Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API docs are available at `http://127.0.0.1:8000/docs`. Set `DATABASE_URL` to use another SQLAlchemy async database URL.

## Endpoints

- `POST /nodes` creates a node and its onboarding alert in one transaction.
- `GET /nodes/{node_id}` reads a node by primary key.
- `GET /nodes/by-hostname/{hostname}` reads a node by hostname.
- `GET /nodes?status_filter=ACTIVE&offset=0&limit=50` lists nodes with alerts eagerly loaded.
- `PATCH /nodes/{node_id}/status` updates status atomically.
- `DELETE /nodes/{node_id}` deletes a node atomically.

Run the API test with `pytest`.

## Standalone Lab App

`fastapi_sqlalchemy_lab.py` is a self-contained devices example. It uses SQLite by default and creates its tables with a `lab_` prefix, so it can safely share the MySQL database with `app.main`.

```bash
DATABASE_URL='mysql+aiomysql://<user>:<password>@127.0.0.1:3307/netpulse_db?charset=utf8mb4' \
	uvicorn fastapi_sqlalchemy_lab:app --host 0.0.0.0 --port 8000 --reload
```

Its interactive docs are available at `http://127.0.0.1:8000/docs`.

## 05. Troubleshooting MySQL + SQLAlchemy

| Error or symptom | Root cause | Resolution |
| --- | --- | --- |
| `MissingGreenlet` after commit | A lazy relationship or expired ORM field is accessed in async code. | Set `expire_on_commit=False` and eager-load relationships with `selectinload(...)`. |
| MySQL server has gone away | MySQL closed an idle pooled connection after `wait_timeout`. | Enable `pool_pre_ping=True` and `pool_recycle=1800` when creating the engine. |
| `cryptography` package is required | MySQL 8 authentication may require `caching_sha2_password` support. | Install `cryptography` in the active virtual environment; it is included in `requirements.txt`. |
| `VARCHAR` requires a length | MySQL requires a size for `VARCHAR` columns. | Declare explicit lengths, such as `String(128)` or `String(512)`. |

### Participant Experiments

Use a disposable database and try one change at a time. Restore the original setting before normal use.

1. **Test `expire_on_commit=True`.** Temporarily change `AsyncSessionLocal` to expire objects on commit. Call `PATCH /devices/{device_id}/status`; response serialization may access expired `node` fields after `db.begin()` exits and raise `MissingGreenlet`.
2. **Remove eager loading.** Temporarily remove `.options(selectinload(DeviceNode.alerts))` from `GET /devices`. Request the endpoint and observe the async lazy-load failure when Pydantic serializes nested alerts. Restore `selectinload(...)` to keep relationship access explicit and avoid N+1 queries.