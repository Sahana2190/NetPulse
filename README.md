# NetPulse

NetPulse is a small modular-monolith API for registering network devices,
tracking online/offline status, and recording an alert when a device transitions
from online to offline.

Device and alert data are stored in memory. Data lasts across requests handled
by the running application and resets when the process restarts.

## Features

- Register and list network devices.
- Retrieve a device by its ID.
- Update a device's online/offline status.
- Record one alert for an online-to-offline transition.
- List alerts and check API health.
- Validate device type, status, and IPv4 addresses.
- Explore the API through interactive Swagger documentation.

## Technology stack

- Python
- FastAPI
- Pydantic
- Uvicorn
- pytest

## Project structure

```text
NetPulse/
├── app/
│   ├── __init__.py
│   ├── events.py
│   ├── main.py
│   ├── models.py
│   ├── repositories/
│   │   ├── __init__.py
│   │   └── device_repository.py
│   ├── routes/
│   │   ├── __init__.py
│   │   └── devices.py
│   └── services/
│       ├── __init__.py
│       └── device_service.py
├── tests/
│   └── test_device_service.py
├── .gitignore
├── README.md
└── requirements.txt
```

## Installation

From the project root, create a virtual environment and install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Activate the virtual environment on Linux

Whenever you open a new terminal, activate the environment from the project root:

```bash
source .venv/bin/activate
```

To leave the environment, run `deactivate`.

## Run the FastAPI application

With the virtual environment active:

```bash
uvicorn app.main:app --reload
```

The API is served at `http://127.0.0.1:8000`. Interactive Swagger
documentation is available at `http://127.0.0.1:8000/docs`; the OpenAPI
document is at `http://127.0.0.1:8000/openapi.json`.

## Run pytest

From the project root with the virtual environment active:

```bash
python -m pytest -q
```

## Architecture

- **Routes** define HTTP endpoints, validate requests with Pydantic models, and
  translate service errors into HTTP responses.
- **Service** enforces device business rules and detects status transitions.
- **Repository** owns the in-memory device and alert storage.
- **Events** creates offline alerts through the repository interface.
