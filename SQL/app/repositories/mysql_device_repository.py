from datetime import timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import AlertResponse, DeviceResponse, StatusUpdate
from app.services.device_service import DeviceAlreadyExistsError


class MySqlDeviceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_device(self, device: DeviceResponse) -> DeviceResponse:
        try:
            if self._session.get(DeviceRow, device.device_id) is not None:
                raise DeviceAlreadyExistsError(f"Device {device.device_id} already exists")

            row = DeviceRow(
                device_id=device.device_id,
                name=device.name,
                device_type=device.device_type,
                ip_address=device.ip_address,
                status=device.status,
                location=device.location,
            )
            self._session.add(row)
            self._session.commit()
            return self._to_device(row)
        except IntegrityError as exc:
            self._session.rollback()
            raise DeviceAlreadyExistsError(
                f"Device {device.device_id} already exists"
            ) from exc
        except Exception:
            self._session.rollback()
            raise

    def list_devices(self) -> list[DeviceResponse]:
        rows = self._session.query(DeviceRow).all()
        return [self._to_device(row) for row in rows]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        row = self._session.get(DeviceRow, device_id)
        return self._to_device(row) if row is not None else None

    def update_status(
        self, device_id: str, status: StatusUpdate | str
    ) -> DeviceResponse | None:
        update = status if isinstance(status, StatusUpdate) else StatusUpdate(status=status)
        try:
            row = self._session.get(DeviceRow, device_id)
            if row is None:
                return None

            row.status = update.status
            self._session.commit()
            return self._to_device(row)
        except Exception:
            self._session.rollback()
            raise

    def save_alert(self, alert: AlertResponse) -> AlertResponse:
        try:
            timestamp = alert.timestamp
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            timestamp = timestamp.astimezone(timezone.utc)
            row = AlertRow(
                device_id=alert.device_id,
                message=alert.message,
                timestamp=timestamp,
            )
            self._session.add(row)
            self._session.commit()
            return self._to_alert(row)
        except Exception:
            self._session.rollback()
            raise

    def list_alerts(self) -> list[AlertResponse]:
        rows = self._session.query(AlertRow).all()
        return [self._to_alert(row) for row in rows]

    @staticmethod
    def _to_device(row: DeviceRow) -> DeviceResponse:
        return DeviceResponse(
            device_id=row.device_id,
            name=row.name,
            device_type=row.device_type,
            ip_address=row.ip_address,
            status=row.status,
            location=row.location,
        )

    @staticmethod
    def _to_alert(row: AlertRow) -> AlertResponse:
        timestamp = row.timestamp
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return AlertResponse(
            device_id=row.device_id,
            message=row.message,
            timestamp=timestamp,
        )
