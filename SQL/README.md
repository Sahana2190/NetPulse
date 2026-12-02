# NetPulse API

A small FastAPI modular monolith with in-memory device storage.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Swagger UI is available at `/docs`.

FastAPI builds `/openapi.json` from the route decorators and Pydantic request/response models. `/docs` renders that generated schema in Swagger UI.

## Start

```bash
cp .env.example .env
source .venv/bin/activate
python -m uvicorn app.main:app --reload
```

Set `NETPULSE_REPOSITORY=mysql` to use MySQL. The default repository is in-memory.

```bash
NETPULSE_REPOSITORY=mysql python -m uvicorn app.main:app --reload
```

## Migrations

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
alembic downgrade -1
alembic upgrade head
alembic history
alembic current
```

For MySQL verification:

```bash
mysql -u netpulse_user -p netpulse -e "SHOW TABLES; SELECT * FROM alembic_version;"
```
