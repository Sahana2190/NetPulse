from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal, Protocol, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from app.sagas.models import utc_now


class EventEnvelope(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    correlation_id: str = Field(min_length=1)
    causation_id: UUID | None = None
    timestamp: datetime = Field(default_factory=utc_now)


class ProbeMarkedOffline(EventEnvelope):
    event_type: Literal["ProbeMarkedOffline"] = "ProbeMarkedOffline"
    probe_id: str = Field(min_length=1)


class IncidentOpened(EventEnvelope):
    event_type: Literal["IncidentOpened"] = "IncidentOpened"
    incident_id: str = Field(min_length=1)
    probe_id: str = Field(min_length=1)


class EscalationNotified(EventEnvelope):
    event_type: Literal["EscalationNotified"] = "EscalationNotified"
    incident_id: str = Field(min_length=1)
    attempts: int = Field(gt=0)


class EscalationFailed(EventEnvelope):
    event_type: Literal["EscalationFailed"] = "EscalationFailed"
    incident_id: str = Field(min_length=1)
    attempts: int = Field(gt=0)
    reason: str = Field(min_length=1)


EventT = TypeVar("EventT", bound=EventEnvelope)
EventHandler = Callable[[Any], None]


class EventBus(Protocol):
    def subscribe(
        self, event_type: type[EventT], handler: Callable[[EventT], None]
    ) -> None: ...

    def publish(self, event: EventEnvelope) -> None: ...


class InMemoryEventBus:
    def __init__(self) -> None:
        self._handlers: dict[type[EventEnvelope], list[EventHandler]] = defaultdict(list)

    def subscribe(
        self, event_type: type[EventT], handler: Callable[[EventT], None]
    ) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: EventEnvelope) -> None:
        for handler in tuple(self._handlers[type(event)]):
            handler(event)


class IncidentRepository(Protocol):
    def create_incident(self, offline_event: ProbeMarkedOffline) -> str: ...

    def mark_escalation_undelivered_and_rollback_auto_paging(
        self, incident_id: str
    ) -> None: ...


class NotificationDispatcher(Protocol):
    def dispatch(self, incident: IncidentOpened) -> None: ...


class IncidentService:
    def __init__(self, bus: EventBus, repository: IncidentRepository) -> None:
        self._bus = bus
        self._repository = repository
        self._handled_escalation_failures: set[UUID] = set()
        bus.subscribe(ProbeMarkedOffline, self._on_probe_marked_offline)
        bus.subscribe(EscalationFailed, self._on_escalation_failed)

    def _on_probe_marked_offline(self, event: ProbeMarkedOffline) -> None:
        incident_id = self._repository.create_incident(event)
        self._bus.publish(
            IncidentOpened(
                correlation_id=event.correlation_id,
                causation_id=event.event_id,
                incident_id=incident_id,
                probe_id=event.probe_id,
            )
        )

    def _on_escalation_failed(self, event: EscalationFailed) -> None:
        if event.event_id in self._handled_escalation_failures:
            return
        self._handled_escalation_failures.add(event.event_id)
        try:
            self._repository.mark_escalation_undelivered_and_rollback_auto_paging(
                event.incident_id
            )
        except Exception:
            self._handled_escalation_failures.remove(event.event_id)
            raise


class NotificationService:
    def __init__(
        self,
        bus: EventBus,
        dispatcher: NotificationDispatcher,
        max_attempts: int = 3,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._bus = bus
        self._dispatcher = dispatcher
        self._max_attempts = max_attempts
        bus.subscribe(IncidentOpened, self._on_incident_opened)

    def _on_incident_opened(self, event: IncidentOpened) -> None:
        for attempt in range(1, self._max_attempts + 1):
            try:
                self._dispatcher.dispatch(event)
            except Exception as error:
                if attempt < self._max_attempts:
                    continue
                self._bus.publish(
                    EscalationFailed(
                        correlation_id=event.correlation_id,
                        causation_id=event.event_id,
                        incident_id=event.incident_id,
                        attempts=attempt,
                        reason=str(error),
                    )
                )
            else:
                self._bus.publish(
                    EscalationNotified(
                        correlation_id=event.correlation_id,
                        causation_id=event.event_id,
                        incident_id=event.incident_id,
                        attempts=attempt,
                    )
                )
                return