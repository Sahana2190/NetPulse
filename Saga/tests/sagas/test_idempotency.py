from uuid import uuid4

from sqlalchemy import select

from app.sagas.models import (
    SagaDomainEventType,
    SagaExecution,
    SagaIdempotencyRecord,
    SagaIdempotencyStatus,
    SagaOutboxMessage,
    SagaOutboxStatus,
    SagaStatus,
    SagaStepDirection,
)
from app.sagas.steps import AssignProbeSlotStep, RetryableSagaStepError, SagaContext


def test_repeating_completed_saga_id_does_not_repeat_side_effects(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    actions: list[str] = []
    saga = saga_builder(database_session, actions)
    saga_id = uuid4()

    first = saga.execute(target_payload, correlation_id="corr-idempotent", saga_id=saga_id)
    second = saga.execute(target_payload, correlation_id="corr-idempotent", saga_id=saga_id)

    assert first.saga_id == second.saga_id == saga_id
    assert second.status is SagaStatus.COMPLETED
    assert actions == [
        "register_node",
        "assign_probe_slot",
        "enable_alert_rule",
        "activate_node",
    ]
    outbox_messages = database_session.scalars(
        select(SagaOutboxMessage).where(SagaOutboxMessage.saga_id == saga_id)
    ).all()
    assert len(outbox_messages) == 4


def test_retry_after_remote_success_reuses_key_without_repeating_effect(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    import pytest

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    saga = saga_builder(
        database_session,
        actions,
        resource_state=resource_state,
        timeout_after_alert_once=True,
    )
    saga_id = uuid4()
    alert_key = f"{saga_id}:enable_alert_rule:FORWARD"

    with pytest.raises(RetryableSagaStepError):
        saga.execute(target_payload, correlation_id="corr-timeout", saga_id=saga_id)

    outbox_message = database_session.get(SagaOutboxMessage, alert_key)
    assert outbox_message is None
    idempotency_record = database_session.get(SagaIdempotencyRecord, alert_key)
    assert idempotency_record is None
    assert resource_state["alert_rules"] == {"rule:RTR-301:300"}

    execution = saga.execute(target_payload, correlation_id="corr-timeout", saga_id=saga_id)

    assert execution.status is SagaStatus.COMPLETED
    assert execution.current_step_index == 4
    assert actions == [
        "register_node",
        "assign_probe_slot",
        "enable_alert_rule",
        "activate_node",
    ]
    assert resource_state["idempotency_keys"].count(alert_key) == 2
    assert resource_state["alert_rules"] == {"rule:RTR-301:300"}
    outbox_message = database_session.get(SagaOutboxMessage, alert_key)
    assert outbox_message is not None
    assert outbox_message.event_type is SagaDomainEventType.STEP_COMPLETED
    assert outbox_message.status is SagaOutboxStatus.PENDING
    idempotency_record = database_session.get(SagaIdempotencyRecord, alert_key)
    assert idempotency_record is not None
    assert idempotency_record.status is SagaIdempotencyStatus.SUCCEEDED
    persisted_execution = database_session.get(SagaExecution, saga_id)
    assert persisted_execution is not None
    assert persisted_execution.status is SagaStatus.COMPLETED


def test_succeeded_registry_record_returns_cached_result(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    saga_id = uuid4()
    idempotency_key = f"{saga_id}:register_node:FORWARD"
    database_session.add(
        SagaExecution(
            saga_id=saga_id,
            correlation_id="corr-cached",
            workflow_type="target_onboarding",
            status=SagaStatus.RUNNING,
            current_step_index=0,
            payload_json=dict(target_payload),
        )
    )
    record = SagaIdempotencyRecord(
        idempotency_key=idempotency_key,
        saga_id=saga_id,
        step_name="register_node",
        direction=SagaStepDirection.FORWARD,
        status=SagaIdempotencyStatus.SUCCEEDED,
        result_json={"node_id": "RTR-301"},
    )
    database_session.add(record)
    database_session.add(
        SagaOutboxMessage(
            idempotency_key=idempotency_key,
            saga_id=saga_id,
            step_name="register_node",
            direction=SagaStepDirection.FORWARD,
            event_type=SagaDomainEventType.STEP_COMPLETED,
            payload_json={"node_id": "RTR-301"},
            status=SagaOutboxStatus.PENDING,
        )
    )
    database_session.commit()

    actions: list[str] = []
    resource_state = {
        "nodes": {
            "RTR-301": {"status": "PROVISIONING", "audit_history": ["registered"]}
        },
        "probe_slots": set(),
        "alert_rules": set(),
    }
    saga = saga_builder(database_session, actions, resource_state=resource_state)

    execution = saga.execute(
        target_payload, correlation_id="corr-cached", saga_id=saga_id
    )

    assert execution.status is SagaStatus.COMPLETED
    assert actions == ["assign_probe_slot", "enable_alert_rule", "activate_node"]
    assert execution.payload_json["_saga_state"]["node_id"] == "RTR-301"


def test_compensation_with_missing_slot_result_is_a_noop_when_unreserved() -> None:
    calls: list[tuple[str | None, str, str]] = []

    class Allocator:
        def release_probe_slot(
            self,
            slot_id: str | None,
            ip_address: str,
            idempotency_key: str,
        ) -> bool:
            calls.append((slot_id, ip_address, idempotency_key))
            return False

    context = SagaContext("corr-compensate", {"ip_address": "192.0.2.31"})
    step = AssignProbeSlotStep(Allocator())
    compensate_key = "saga-1:assign_probe_slot:COMPENSATE"

    compensated = step.compensate(context, compensate_key)

    assert compensated is False
    assert context.state == {}
    assert calls == [(None, "192.0.2.31", compensate_key)]