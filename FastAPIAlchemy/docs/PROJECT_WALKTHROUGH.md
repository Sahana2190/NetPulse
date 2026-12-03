# NetPulse FastAPI + SQLAlchemy Walkthrough

This guide explains the project from the beginning: what each part does, how a request reaches the database, how transactions protect data, and how to run and test the APIs.

## 1. What We Built

The workspace contains two small FastAPI applications that teach the same async database ideas with different routes:

| Application | Start command | Main routes | Purpose |
| --- | --- | --- | --- |
| CRUD API | `uvicorn app.main:app --reload` | `/nodes` | Shows create, read, list, status update, and delete operations. |
| Standalone lab | `uvicorn fastapi_sqlalchemy_lab:app --reload` | `/devices` | Shows onboarding, duplicate-hostname handling, alert creation, status changes, and listing. |

Both applications use SQLAlchemy's async API. The CRUD API defaults to `netpulse.db`; the lab app defaults to `netpulse_lab.db`. When pointed at the same MySQL database, the lab app uses `lab_`-prefixed tables to avoid colliding with the CRUD API's tables.

## 2. Project Map

| Path | What it is responsible for |
| --- | --- |
| `app/main.py` | `/nodes` routes and application startup. |
| `app/database.py` | Database URL, async engine, session factory, and request-scoped session dependency. |
| `app/models.py` | SQLAlchemy tables and the DeviceNode-to-AlertEvent relationship for `/nodes`. |
| `app/schemas.py` | Pydantic request and response shapes for `/nodes`. |
| `fastapi_sqlalchemy_lab.py` | A self-contained `/devices` app with its own models, schemas, engine, and routes. |
| `tests/test_api.py` | CRUD API tests for `/nodes`. |
| `tests/test_fastapi_sqlalchemy.py` | Async HTTP tests for the standalone lab app. |
| `requirements.txt` | Runtime and testing packages. |

## 3. How a Request Reaches the Database

The client sends JSON over HTTP. FastAPI matches the URL to a route, Pydantic checks request data, and `Depends(get_db)` provides an async SQLAlchemy session. The route uses that session to run SQL through the engine. A response schema then converts the returned Python/ORM data to JSON.

```mermaid
flowchart LR
    Client[Browser or curl] --> Route[FastAPI route]
    Route --> Validate[Pydantic validation]
    Route --> Dependency[Depends: get_db]
    Dependency --> Session[AsyncSession]
    Session --> Engine[Async SQLAlchemy engine]
    Engine --> Database[(SQLite or MySQL)]
    Route --> ORM[SQLAlchemy models]
    ORM <--> Database
    Route --> Response[Pydantic response model]
    Response --> Client
```

### The main pieces in plain language

- **Engine:** manages database connections and the SQL dialect/driver. The lab app uses `aiosqlite` for SQLite or `aiomysql` for MySQL.
- **Session:** a short-lived workspace for database operations. It tracks changes and coordinates transactions; it is not the database itself.
- **ORM model:** a Python class that maps to a database table, such as `DeviceNode`.
- **Pydantic schema:** describes input and output data. It validates incoming JSON and controls what the API returns.
- **Dependency:** FastAPI's way to provide shared objects, such as a database session, to a route.
- **Async/await:** lets Python pause while database I/O is in progress, rather than blocking the whole server thread.

## 4. How the Tables Relate

One device can have zero or many alert events. Each alert belongs to one device through `device_id`, a foreign key.

```mermaid
erDiagram
    DEVICE_NODE ||--o{ ALERT_EVENT : has
    DEVICE_NODE {
        int id PK
        string hostname
        string ip_address
        string status
    }
    ALERT_EVENT {
        int id PK
        int device_id FK
        string severity
        string message
    }
```

The table names differ between the two applications:

- `/nodes`: `device_nodes` and `alert_events`.
- `/devices`: `lab_device_nodes` and `lab_alert_events`.

The `lab_` prefix is a namespace for this teaching app. It lets both apps share one database without silently treating two different table definitions as the same schema.

## 5. Creating a Device: Flush, Then Commit

The lab app creates a device and its onboarding alert in one transaction. The database must assign the device's primary key before the alert can store it as `device_id`.

```mermaid
sequenceDiagram
    participant C as Client
    participant F as FastAPI route
    participant S as AsyncSession
    participant DB as Database
    C->>F: POST /devices
    F->>S: begin transaction
    F->>S: add DeviceNode
    F->>S: flush()
    S->>DB: INSERT device row
    DB-->>S: generated device ID
    F->>S: add AlertEvent(device_id=ID)
    S->>DB: INSERT alert row on flush
    F->>S: exit transaction block
    S->>DB: COMMIT both rows
    F-->>C: 201 Created with device and alert
```

`flush()` sends pending SQL to the database while keeping the transaction open. It is why `node.id` is available inside the transaction. It does **not** make the change permanent by itself. Exiting `async with db.begin()` normally commits; an exception causes a rollback.

This gives an all-or-nothing result:

```mermaid
flowchart TD
    Begin[Begin transaction] --> InsertNode[Insert device]
    InsertNode --> InsertAlert[Insert onboarding alert]
    InsertAlert --> Success{Did every operation succeed?}
    Success -->|Yes| Commit[Commit both rows]
    Success -->|No| Rollback[Rollback transaction]
```

If the hostname is already in use, the unique constraint raises `IntegrityError`. The lab route catches it and returns `409 Conflict`; the failed transaction does not leave a second alert behind.

## 6. Reading and Eager Loading

The CRUD API demonstrates several kinds of reads:

- `await db.get(DeviceNode, node_id)` looks up a row by primary key.
- `select(DeviceNode).where(DeviceNode.hostname == hostname)` filters by a column.
- `selectinload(DeviceNode.alerts)` asks SQLAlchemy to load related alerts before the response is serialized.

The list routes return nested device-and-alert data. Without eager loading, accessing `device.alerts` may cause an extra query for every device (the **N+1 query problem**). In async code, an implicit lazy query during Pydantic serialization can also raise `MissingGreenlet`, because serialization is not an `await`-able database operation.

`selectinload` fetches the devices and then fetches their alerts in a separate batched query. The response can then serialize the already-loaded data safely.

## 7. Updating Status

The lab app's `PATCH /devices/{device_id}/status` loads the device and its alerts, changes the status, and adds a `WARNING` alert in the same transaction. The response contains the new status and both the original and new alerts.

```mermaid
flowchart LR
    Active[ACTIVE] -->|PATCH new_status=MAINTENANCE| Update[Update device row]
    Update --> Alert[Append WARNING alert]
    Alert --> Commit[Commit transaction]
    Commit --> Maintenance[Return MAINTENANCE and alerts]
```

The two APIs accept different patch formats:

```bash
# Standalone lab: status is a query parameter
curl -X PATCH 'http://127.0.0.1:8000/devices/DEVICE_ID/status?new_status=MAINTENANCE'

# CRUD API: status is a JSON field
curl -X PATCH 'http://127.0.0.1:8000/nodes/DEVICE_ID/status' \
  -H 'Content-Type: application/json' \
  -d '{"status":"MAINTENANCE"}'
```

## 8. The Two API Surfaces

| Operation | CRUD API (`app.main`) | Standalone lab (`fastapi_sqlalchemy_lab.py`) |
| --- | --- | --- |
| Create | `POST /nodes` | `POST /devices` |
| Read by ID | `GET /nodes/{node_id}` | Not implemented |
| Read by hostname | `GET /nodes/by-hostname/{hostname}` | Not implemented |
| List | `GET /nodes?status_filter=ACTIVE&offset=0&limit=50` | `GET /devices` |
| Update status | `PATCH /nodes/{node_id}/status` with JSON | `PATCH /devices/{device_id}/status?new_status=...` |
| Delete | `DELETE /nodes/{node_id}` | Not implemented |

Both create routes insert the device and an initial INFO alert. The lab app additionally maps a duplicate hostname to HTTP 409. The CRUD API has a unique hostname constraint, but currently does not translate that database error into a custom 409 response.

## 9. Run the Apps

### Install packages

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Run the CRUD API with SQLite

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` to try its routes.

### Run the lab app with MySQL

MySQL is optional; SQLite is the default for both apps. In this workspace, MySQL is published on host port `3307` because port `3306` was already occupied by a local MariaDB service.

```bash
export DATABASE_URL='mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3307/netpulse_db?charset=utf8mb4'
uvicorn fastapi_sqlalchemy_lab:app --host 0.0.0.0 --port 8000 --reload
```

The lab app enables `pool_pre_ping` and `pool_recycle` for MySQL connections and uses `expire_on_commit=False`. The sample credentials are for local learning only; don't reuse them in production. Binding to `0.0.0.0` listens on all network interfaces; use `127.0.0.1` if access should be local-only.

## 10. Run the Tests

```bash
.venv/bin/python -m pytest -q
```

The suite covers transactional onboarding, duplicate-hostname rollback, eager-loaded alerts, status changes, deletion/cascade behavior in the CRUD API, and a 404 for an unknown lab device. The lab tests use `test_netpulse.db` by default and remove their tables after each test. If using MySQL, set `TEST_DATABASE_URL` to a separate database whose name contains `test`; the test fixture resets the lab tables in that database.

## 11. Common Pitfalls

| Symptom | Why it happens | What to do |
| --- | --- | --- |
| `MissingGreenlet` while building a response | SQLAlchemy tries to load an expired field or lazy relationship without an explicit `await`. | Keep `expire_on_commit=False` where appropriate and eager-load response relationships with `selectinload`. |
| MySQL says the server has gone away | An idle connection was closed by MySQL. | The lab engine uses `pool_pre_ping=True` and `pool_recycle=1800`. |
| MySQL authentication mentions `cryptography` | The selected MySQL authentication method needs the package. | Install from `requirements.txt` inside the active virtual environment. |
| MySQL rejects a `VARCHAR` definition | A string column has no maximum length. | Give every SQLAlchemy `String` an explicit size, such as `String(128)`. |
| Duplicate hostname | A unique database constraint prevents a second device with the same hostname. | Use a new hostname, or expect HTTP 409 from the standalone lab app. |

## 12. Safe Learning Experiments

Use the isolated SQLite test database, change one setting at a time, and restore it afterward. Don't run failure experiments against important MySQL data.

1. **Try `expire_on_commit=True`.** Temporarily change `AsyncSessionLocal` in `fastapi_sqlalchemy_lab.py`. After the PATCH transaction commits, the ORM object is expired; response serialization may try to read it and raise `MissingGreenlet`.
2. **Remove `selectinload`.** Temporarily remove `.options(selectinload(DeviceNode.alerts))` from the lab app's `GET /devices` query. Serializing nested alerts may trigger an implicit async lazy load and fail. Restore eager loading after observing the behavior.

## 13. Quick Glossary

- **Primary key:** the unique ID for one row, such as `DeviceNode.id`.
- **Foreign key:** a column that points to another table's primary key, such as `AlertEvent.device_id`.
- **Transaction:** a group of database changes that either all commit or all roll back.
- **Flush:** send pending changes to the database without committing the transaction.
- **Commit:** make the transaction's changes permanent.
- **Rollback:** undo uncommitted changes after a failure.
- **Eager loading:** load related rows before code needs them, avoiding hidden I/O and many small queries.