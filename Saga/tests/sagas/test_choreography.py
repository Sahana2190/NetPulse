from app.sagas.choreography import (
    EscalationFailed,
    EscalationNotified,
    EventEnvelope,
    EventBus,
    IncidentOpened,
    IncidentService,
    InMemoryEventBus,
    NotificationService,
    ProbeMarkedOffline,
)


def test_event_bus_delivers_event_to_subscriber() -> None:
    bus: EventBus = InMemoryEventBus()
    received: list[ProbeMarkedOffline] = []
    event = ProbeMarkedOffline(
        correlation_id="corr-event-1",
        probe_id="probe-301",
    )
    bus.subscribe(ProbeMarkedOffline, received.append)

    bus.publish(event)

    assert received == [event]


def test_event_envelopes_include_correlation_causation_and_timestamp() -> None:
    event = ProbeMarkedOffline(
        correlation_id="corr-event-2",
        probe_id="probe-302",
    )

    assert event.event_id is not None
    assert event.correlation_id == "corr-event-2"
    assert event.causation_id is None
    assert event.timestamp.tzinfo is not None


def test_offline_event_opens_incident_and_notifies_escalation() -> None:
    class IncidentRepository:
        def __init__(self) -> None:
            self.created_from: list[ProbeMarkedOffline] = []

        def create_incident(self, offline_event: ProbeMarkedOffline) -> str:
            self.created_from.append(offline_event)
            return "incident-42"

        def mark_escalation_undelivered_and_rollback_auto_paging(
            self, incident_id: str
        ) -> None:
            raise AssertionError(f"unexpected compensation for {incident_id}")

    class NotificationDispatcher:
        def __init__(self) -> None:
            self.dispatched: list[IncidentOpened] = []

        def dispatch(self, incident: IncidentOpened) -> None:
            self.dispatched.append(incident)

    bus = InMemoryEventBus()
    incidents = IncidentRepository()
    dispatcher = NotificationDispatcher()
    IncidentService(bus, incidents)
    NotificationService(bus, dispatcher)
    notified: list[EscalationNotified] = []
    bus.subscribe(EscalationNotified, notified.append)
    offline_event = ProbeMarkedOffline(
        correlation_id="corr-offline-42",
        probe_id="probe-42",
    )

    bus.publish(offline_event)

    assert incidents.created_from == [offline_event]
    assert len(dispatcher.dispatched) == 1
    opened_event = dispatcher.dispatched[0]
    assert opened_event.incident_id == "incident-42"
    assert opened_event.probe_id == "probe-42"
    assert opened_event.causation_id == offline_event.event_id
    assert len(notified) == 1
    assert notified[0].event_type == "EscalationNotified"
    assert notified[0].correlation_id == offline_event.correlation_id
    assert notified[0].incident_id == "incident-42"
    assert notified[0].causation_id == opened_event.event_id


def test_exhausted_notification_retries_emit_compensation_event() -> None:
    class IncidentRepository:
        def __init__(self) -> None:
            self.undelivered_incidents: list[str] = []

        def create_incident(self, offline_event: ProbeMarkedOffline) -> str:
            return "incident-43"

        def mark_escalation_undelivered_and_rollback_auto_paging(
            self, incident_id: str
        ) -> None:
            self.undelivered_incidents.append(incident_id)

    class FailingNotificationDispatcher:
        def __init__(self) -> None:
            self.attempts = 0
            self.received: list[IncidentOpened] = []

        def dispatch(self, incident: IncidentOpened) -> None:
            self.attempts += 1
            self.received.append(incident)
            raise RuntimeError("notification provider unavailable")

    bus = InMemoryEventBus()
    incidents = IncidentRepository()
    dispatcher = FailingNotificationDispatcher()
    IncidentService(bus, incidents)
    NotificationService(bus, dispatcher, max_attempts=2)
    failed: list[EscalationFailed] = []
    bus.subscribe(EscalationFailed, failed.append)
    emitted_events: list[EventEnvelope] = []
    for event_type in (
        ProbeMarkedOffline,
        IncidentOpened,
        EscalationNotified,
        EscalationFailed,
    ):
        bus.subscribe(event_type, emitted_events.append)
    offline_event = ProbeMarkedOffline(
        correlation_id="corr-offline-43",
        probe_id="probe-43",
    )

    bus.publish(offline_event)

    assert dispatcher.attempts == 2
    assert len(dispatcher.received) == 2
    assert len(failed) == 1
    assert failed[0].event_type == "EscalationFailed"
    assert failed[0].correlation_id == offline_event.correlation_id
    assert failed[0].causation_id == dispatcher.received[0].event_id
    assert failed[0].attempts == 2
    assert failed[0].reason == "notification provider unavailable"
    assert incidents.undelivered_incidents == ["incident-43"]
    assert {event.correlation_id for event in emitted_events} == {
        offline_event.correlation_id
    }
    assert {type(event) for event in emitted_events} == {
        ProbeMarkedOffline,
        IncidentOpened,
        EscalationFailed,
    }

    bus.publish(failed[0])

    assert incidents.undelivered_incidents == ["incident-43"]