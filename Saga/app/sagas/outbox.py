from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.sagas.models import (
    SagaDeadLetter,
    SagaDomainEventType,
    SagaIdempotencyRecord,
    SagaOutboxMessage,
    SagaOutboxStatus,
    SagaStepDirection,
)


class SagaOutboxRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_step_event(
        self,
        record: SagaIdempotencyRecord,
        event_type: SagaDomainEventType,
        payload: dict[str, Any],
    ) -> SagaOutboxMessage:
        message = SagaOutboxMessage(
            idempotency_key=record.idempotency_key,
            saga_id=record.saga_id,
            step_name=record.step_name,
            direction=record.direction,
            event_type=event_type,
            payload_json=payload,
            status=SagaOutboxStatus.PENDING,
        )
        self._session.add(message)
        return message

    def add_intervention_event(
        self,
        dead_letter: SagaDeadLetter,
        payload: dict[str, Any],
        priority: int = 100,
    ) -> SagaOutboxMessage:
        message = SagaOutboxMessage(
            idempotency_key=f"{dead_letter.saga_id}:intervention:{dead_letter.id}",
            saga_id=dead_letter.saga_id,
            step_name=dead_letter.step_name,
            event_type=SagaDomainEventType.INTERVENTION_REQUIRED,
            direction=SagaStepDirection.COMPENSATE,
            payload_json=payload,
            status=SagaOutboxStatus.PENDING,
            priority=priority,
        )
        self._session.add(message)
        return message