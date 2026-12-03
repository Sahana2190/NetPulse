import logging
from uuid import uuid4

from sqlalchemy import select

from app.sagas.models import (
    SagaDomainEventType,
    SagaDeadLetter,
    SagaExecution,
    SagaIdempotencyRecord,
    SagaIdempotencyStatus,
    SagaOutboxMessage,
    SagaOutboxStatus,
    SagaStatus,
    SagaStepDirection,
    SagaStepStatus,
)
from app.sagas.orchestrator import SagaCompensationError


def test_onboarding_completes_steps_and_logs_correlation(
    database_session,
    saga_builder,
    target_payload,
    caplog,
) -> None:
    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    saga = saga_builder(database_session, actions, resource_state=resource_state)
    saga_id = uuid4()

    with caplog.at_level(logging.INFO, logger="app.sagas.orchestrator"):
        execution = saga.execute(
            target_payload, correlation_id="corr-onboard-1", saga_id=saga_id
        )

    assert execution.status is SagaStatus.COMPLETED
    assert execution.current_step_index == 4
    assert execution.payload_json["_saga_state"] == {
        "node_id": "RTR-301",
        "probe_slot_id": "slot:192.0.2.31",
        "alert_rule_id": "rule:RTR-301:300",
        "node_active": True,
    }
    assert [log.step_name for log in execution.step_logs] == [
        "register_node",
        "assign_probe_slot",
        "enable_alert_rule",
        "activate_node",
    ]
    assert all(log.direction is SagaStepDirection.FORWARD for log in execution.step_logs)
    assert all(log.status is SagaStepStatus.COMPLETED for log in execution.step_logs)
    assert actions == [
        "register_node",
        "assign_probe_slot",
        "enable_alert_rule",
        "activate_node",
    ]
    assert resource_state["nodes"]["RTR-301"]["status"] == "ACTIVE"
    assert resource_state["probe_slots"] == {"slot:192.0.2.31"}
    assert resource_state["alert_rules"] == {"rule:RTR-301:300"}
    assert set(resource_state["idempotency_keys"]) == {
        f"{saga_id}:register_node:FORWARD",
        f"{saga_id}:assign_probe_slot:FORWARD",
        f"{saga_id}:enable_alert_rule:FORWARD",
        f"{saga_id}:activate_node:FORWARD",
    }
    outbox_messages = database_session.scalars(
        select(SagaOutboxMessage).where(SagaOutboxMessage.saga_id == saga_id)
    ).all()
    assert {message.idempotency_key for message in outbox_messages} == set(
        resource_state["idempotency_keys"]
    )
    assert all(message.status is SagaOutboxStatus.PENDING for message in outbox_messages)
    assert all(
        message.event_type is SagaDomainEventType.STEP_COMPLETED
        for message in outbox_messages
    )
    idempotency_records = database_session.scalars(
        select(SagaIdempotencyRecord).where(SagaIdempotencyRecord.saga_id == saga_id)
    ).all()
    assert all(
        record.status is SagaIdempotencyStatus.SUCCEEDED for record in idempotency_records
    )
    assert any(
        record.event == "saga_completed"
        and record.correlation_id == "corr-onboard-1"
        for record in caplog.records
    )


def test_failed_downstream_step_compensates_completed_steps_in_lifo_order(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    import pytest

    from app.sagas.steps import SagaStepError

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    saga = saga_builder(
        database_session,
        actions,
        fail_alert=True,
        resource_state=resource_state,
    )

    with pytest.raises(SagaStepError) as raised:
        saga.execute(target_payload, correlation_id="corr-onboard-fail")

    execution = database_session.scalar(select(SagaExecution))
    assert execution is not None
    assert raised.value.step_name == "enable_alert_rule"
    assert execution.status is SagaStatus.ROLLED_BACK
    assert execution.current_step_index == 2
    assert "alert service unavailable" in execution.error_reason
    assert actions == [
        "register_node",
        "assign_probe_slot",
        "enable_alert_rule",
        "disable_alert_rule",
        "release_probe_slot",
        "deactivate_node",
    ]
    assert [log.direction for log in execution.step_logs] == [
        SagaStepDirection.FORWARD,
        SagaStepDirection.FORWARD,
        SagaStepDirection.FORWARD,
        SagaStepDirection.COMPENSATE,
        SagaStepDirection.COMPENSATE,
        SagaStepDirection.COMPENSATE,
    ]
    assert execution.step_logs[2].status is SagaStepStatus.FAILED
    assert execution.step_logs[3].status is SagaStepStatus.NO_OP_COMPENSATED
    assert resource_state["nodes"]["RTR-301"]["status"] == "INACTIVE"
    assert resource_state["nodes"]["RTR-301"]["audit_history"] == [
        "registered",
        "deactivated",
    ]
    assert resource_state["probe_slots"] == set()
    assert resource_state["alert_rules"] == set()
    outbox_messages = database_session.scalars(
        select(SagaOutboxMessage).where(SagaOutboxMessage.saga_id == execution.saga_id)
    ).all()
    assert {
        message.idempotency_key: message.event_type for message in outbox_messages
    } == {
        f"{execution.saga_id}:register_node:FORWARD": SagaDomainEventType.STEP_COMPLETED,
        f"{execution.saga_id}:assign_probe_slot:FORWARD": SagaDomainEventType.STEP_COMPLETED,
        f"{execution.saga_id}:enable_alert_rule:COMPENSATE": SagaDomainEventType.STEP_COMPENSATED,
        f"{execution.saga_id}:assign_probe_slot:COMPENSATE": SagaDomainEventType.STEP_COMPENSATED,
        f"{execution.saga_id}:register_node:COMPENSATE": SagaDomainEventType.STEP_COMPENSATED,
    }
    assert all(message.status is SagaOutboxStatus.PENDING for message in outbox_messages)


def test_probe_timeout_without_reservation_is_noop_compensated_before_step_one(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    import pytest

    from app.sagas.steps import SagaStepError

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    saga = saga_builder(
        database_session,
        actions,
        resource_state=resource_state,
        fail_probe_before_reservation=True,
    )

    with pytest.raises(SagaStepError) as raised:
        saga.execute(target_payload, correlation_id="corr-probe-timeout")

    execution = database_session.scalar(select(SagaExecution))
    assert execution is not None
    assert raised.value.step_name == "assign_probe_slot"
    assert execution.status is SagaStatus.ROLLED_BACK
    assert actions == [
        "register_node",
        "assign_probe_slot",
        "release_probe_slot",
        "deactivate_node",
    ]
    assert [log.step_name for log in execution.step_logs] == [
        "register_node",
        "assign_probe_slot",
        "assign_probe_slot",
        "register_node",
    ]
    assert execution.step_logs[2].direction is SagaStepDirection.COMPENSATE
    assert execution.step_logs[2].status is SagaStepStatus.NO_OP_COMPENSATED
    assert execution.step_logs[3].direction is SagaStepDirection.COMPENSATE
    assert execution.step_logs[3].status is SagaStepStatus.COMPLETED
    assert resource_state["probe_slots"] == set()
    assert resource_state["nodes"]["RTR-301"]["status"] == "INACTIVE"
    slot_compensation = database_session.get(
        SagaOutboxMessage,
        f"{execution.saga_id}:assign_probe_slot:COMPENSATE",
    )
    assert slot_compensation is not None
    assert slot_compensation.event_type is SagaDomainEventType.STEP_COMPENSATED
    assert slot_compensation.payload_json["outcome"] == "NO_OP_COMPENSATED"


def test_transient_release_probe_slot_failure_succeeds_on_third_attempt(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    import pytest

    from app.sagas.steps import SagaStepError

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    delays: list[float] = []
    saga = saga_builder(
        database_session,
        actions,
        fail_alert=True,
        fail_release_probe_times=2,
        resource_state=resource_state,
        saga_options={
            "compensation_max_attempts": 3,
            "compensation_base_delay_seconds": 0.2,
            "compensation_max_delay_seconds": 1.0,
            "compensation_sleeper": delays.append,
            "compensation_random": lambda lower, upper: upper / 2,
        },
    )

    with pytest.raises(SagaStepError):
        saga.execute(target_payload, correlation_id="corr-compensation-retry")

    execution = database_session.scalar(select(SagaExecution))
    assert execution is not None
    assert execution.status is SagaStatus.ROLLED_BACK
    assert actions.count("release_probe_slot") == 3
    assert delays == [0.1, 0.2]
    retry_log = next(
        log
        for log in execution.step_logs
        if log.step_name == "assign_probe_slot"
        and log.direction is SagaStepDirection.COMPENSATE
    )
    assert retry_log.status is SagaStepStatus.COMPLETED
    assert retry_log.attempt_count == 3
    assert resource_state["probe_slots"] == set()


def test_exhausted_compensation_attempts_dead_letter_and_alert(
    database_session,
    saga_builder,
    target_payload,
    caplog,
) -> None:
    import pytest

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    saga = saga_builder(
        database_session,
        actions,
        fail_alert=True,
        fail_disable_alert_times=5,
        resource_state=resource_state,
        saga_options={
            "compensation_max_attempts": 2,
            "compensation_base_delay_seconds": 0,
            "compensation_max_delay_seconds": 0,
            "compensation_sleeper": lambda delay: None,
            "compensation_random": lambda lower, upper: lower,
        },
    )

    with caplog.at_level(logging.ERROR, logger="app.sagas.orchestrator"):
        with pytest.raises(SagaCompensationError):
            saga.execute(target_payload, correlation_id="corr-compensation-dlq")

    execution = database_session.scalar(select(SagaExecution))
    assert execution is not None
    assert execution.status is SagaStatus.COMPENSATION_FAILED
    assert actions.count("disable_alert_rule") == 2
    compensation_log = next(
        log
        for log in execution.step_logs
        if log.step_name == "enable_alert_rule"
        and log.direction is SagaStepDirection.COMPENSATE
    )
    assert compensation_log.status is SagaStepStatus.FAILED
    assert compensation_log.attempt_count == 2
    assert any(
        record.message == "saga_intervention_required" for record in caplog.records
    )
    dead_letter = database_session.scalar(
        select(SagaDeadLetter).where(SagaDeadLetter.saga_id == execution.saga_id)
    )
    assert dead_letter is not None
    assert dead_letter.failed_step_index == 2
    assert dead_letter.step_name == "enable_alert_rule"
    assert "alert service temporarily unavailable" in dead_letter.exception_traceback
    assert dead_letter.payload_json == execution.payload_json
    intervention_event = database_session.scalar(
        select(SagaOutboxMessage).where(
            SagaOutboxMessage.saga_id == execution.saga_id,
            SagaOutboxMessage.event_type == SagaDomainEventType.INTERVENTION_REQUIRED,
        )
    )
    assert intervention_event is not None
    assert intervention_event.priority == 100
    assert intervention_event.payload_json["failed_step_index"] == 2


def test_operator_can_resume_failed_compensation_from_dead_letter(
    database_session,
    saga_builder,
    target_payload,
) -> None:
    import pytest

    actions: list[str] = []
    resource_state = {"nodes": {}, "probe_slots": set(), "alert_rules": set()}
    failure_control = {"remaining": 3}
    saga = saga_builder(
        database_session,
        actions,
        fail_alert=True,
        fail_release_probe_times=3,
        release_failure_control=failure_control,
        resource_state=resource_state,
        saga_options={
            "compensation_max_attempts": 3,
            "compensation_base_delay_seconds": 0,
            "compensation_max_delay_seconds": 0,
            "compensation_sleeper": lambda delay: None,
            "compensation_random": lambda lower, upper: lower,
        },
    )

    with pytest.raises(SagaCompensationError):
        saga.execute(target_payload, correlation_id="corr-compensation-recovery")

    execution = database_session.scalar(select(SagaExecution))
    assert execution is not None
    assert execution.status is SagaStatus.COMPENSATION_FAILED
    assert actions.count("release_probe_slot") == 3
    dead_letter = database_session.scalar(
        select(SagaDeadLetter).where(SagaDeadLetter.saga_id == execution.saga_id)
    )
    assert dead_letter is not None
    assert dead_letter.failed_step_index == 1
    assert dead_letter.step_name == "assign_probe_slot"
    failure_control["remaining"] = 0

    recovered = saga.resume_failed_compensation(execution.saga_id)

    assert recovered.status is SagaStatus.ROLLED_BACK
    assert actions.count("release_probe_slot") == 4
    assert actions[-2:] == ["release_probe_slot", "deactivate_node"]
    assert resource_state["probe_slots"] == set()
    dead_letters = database_session.scalars(
        select(SagaDeadLetter).where(SagaDeadLetter.saga_id == execution.saga_id)
    ).all()
    assert dead_letters
    assert all(dead_letter.resolved_at is not None for dead_letter in dead_letters)