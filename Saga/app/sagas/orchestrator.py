from __future__ import annotations

import logging
import math
import random
import time
import traceback
from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.sagas.models import (
    SagaDomainEventType,
    SagaDeadLetter,
    SagaExecution,
    SagaIdempotencyRecord,
    SagaIdempotencyStatus,
    SagaStatus,
    SagaStepDirection,
    SagaStepLog,
    SagaStepStatus,
    utc_now,
)
from app.sagas.outbox import SagaOutboxRepository
from app.sagas.steps import (
    ActivateNodeStep,
    AlertRuleManager,
    AssignProbeSlotStep,
    EnableAlertRuleStep,
    NodeRepository,
    ProbeSlotAllocator,
    RegisterNodeStep,
    SagaContext,
    RetryableSagaStepError,
    SagaStep,
    SagaStepError,
)


class SagaAlreadyExistsError(RuntimeError):
    pass


class SagaCompensationError(RuntimeError):
    pass


class TargetOnboardingSaga:
    workflow_type = "target_onboarding"

    def __init__(
        self,
        session: Session,
        node_repository: NodeRepository,
        probe_allocator: ProbeSlotAllocator,
        alert_rule_manager: AlertRuleManager,
        logger: logging.Logger | None = None,
        *,
        compensation_max_attempts: int = 3,
        compensation_base_delay_seconds: float = 0.1,
        compensation_max_delay_seconds: float = 5.0,
        compensation_sleeper: Callable[[float], None] = time.sleep,
        compensation_random: Callable[[float, float], float] = random.uniform,
    ) -> None:
        if not 1 <= compensation_max_attempts <= 3:
            raise ValueError("compensation_max_attempts must be between 1 and 3")
        if (
            not math.isfinite(compensation_base_delay_seconds)
            or not math.isfinite(compensation_max_delay_seconds)
            or compensation_base_delay_seconds < 0
            or compensation_max_delay_seconds < compensation_base_delay_seconds
        ):
            raise ValueError("compensation delay bounds must be finite and non-negative")
        self._session = session
        self._outbox = SagaOutboxRepository(session)
        self._logger = logger or logging.getLogger(__name__)
        self._compensation_max_attempts = compensation_max_attempts
        self._compensation_base_delay_seconds = compensation_base_delay_seconds
        self._compensation_max_delay_seconds = compensation_max_delay_seconds
        self._compensation_sleeper = compensation_sleeper
        self._compensation_random = compensation_random
        self._steps: tuple[SagaStep, ...] = (
            RegisterNodeStep(node_repository),
            AssignProbeSlotStep(probe_allocator),
            EnableAlertRuleStep(alert_rule_manager),
            ActivateNodeStep(node_repository),
        )

    def execute(
        self,
        target: Mapping[str, Any],
        correlation_id: str,
        saga_id: UUID | None = None,
    ) -> SagaExecution:
        if not correlation_id:
            raise ValueError("correlation_id is required")

        execution_id = saga_id or uuid4()
        existing = self._session.get(SagaExecution, execution_id)
        if existing is not None:
            if existing.status is SagaStatus.COMPLETED:
                return existing
            if existing.status not in (SagaStatus.PENDING, SagaStatus.RUNNING):
                raise SagaAlreadyExistsError(f"Saga {execution_id} already exists")
            execution = existing
            persisted_payload = dict(execution.payload_json)
            state = persisted_payload.pop("_saga_state", {})
            context = SagaContext(correlation_id, persisted_payload, dict(state))
            start_index = execution.current_step_index
        else:
            execution = SagaExecution(
                saga_id=execution_id,
                correlation_id=correlation_id,
                workflow_type=self.workflow_type,
                status=SagaStatus.PENDING,
                current_step_index=0,
                payload_json=dict(target),
            )
            self._session.add(execution)
            self._session.commit()
            context = SagaContext(correlation_id, dict(target))
            start_index = 0

        execution.status = SagaStatus.RUNNING
        self._session.commit()
        completed_steps = list(enumerate(self._steps[:start_index]))

        for step_index, step in enumerate(self._steps[start_index:], start=start_index):
            execution.current_step_index = step_index
            step_log = next(
                (
                    log
                    for log in execution.step_logs
                    if log.step_name == step.name
                    and log.direction is SagaStepDirection.FORWARD
                    and log.status is SagaStepStatus.RUNNING
                ),
                None,
            )
            if step_log is None:
                step_log = SagaStepLog(
                    step_name=step.name,
                    direction=SagaStepDirection.FORWARD,
                    status=SagaStepStatus.RUNNING,
                    started_at=utc_now(),
                )
                execution.step_logs.append(step_log)
            self._session.commit()
            self._log_event("saga_step_started", execution, step.name, "FORWARD")
            idempotency_key = self._idempotency_key(
                execution_id, step.name, SagaStepDirection.FORWARD
            )

            try:
                record = self._get_or_create_idempotency_record(
                    idempotency_key,
                    execution_id,
                    step.name,
                    SagaStepDirection.FORWARD,
                )
                if record.status is SagaIdempotencyStatus.SUCCEEDED:
                    context.state.clear()
                    context.state.update(record.result_json)
                else:
                    step.execute(context, idempotency_key)
                    record.status = SagaIdempotencyStatus.SUCCEEDED
                    record.result_json = dict(context.state)
                    record.effect_applied = True
                    record.succeeded_at = utc_now()
                    self._outbox.add_step_event(
                        record,
                        SagaDomainEventType.STEP_COMPLETED,
                        context.persisted_payload(),
                    )

                step_log.status = SagaStepStatus.COMPLETED
                step_log.completed_at = utc_now()
                execution.current_step_index = step_index + 1
                execution.payload_json = context.persisted_payload()
                self._session.commit()
            except Exception as error:
                failure = error if isinstance(error, SagaStepError) else SagaStepError(
                    step.name, str(error)
                )
                self._session.rollback()
                record = self._session.get(SagaIdempotencyRecord, idempotency_key)
                execution = self._session.get(SagaExecution, execution_id)
                step_log = self._session.get(SagaStepLog, step_log.id)
                if execution is None or step_log is None:
                    raise RuntimeError("Saga state disappeared after a failed step") from error

                retryable = isinstance(failure, RetryableSagaStepError)
                if record is not None:
                    record.status = (
                        SagaIdempotencyStatus.PENDING
                        if retryable
                        else SagaIdempotencyStatus.FAILED
                    )
                step_log.status = SagaStepStatus.FAILED
                step_log.completed_at = utc_now()
                execution.status = SagaStatus.RUNNING if retryable else SagaStatus.COMPENSATING
                execution.error_reason = str(failure)
                execution.payload_json = context.persisted_payload()
                self._session.commit()
                self._log_event("saga_step_failed", execution, step.name, "FORWARD")
                if retryable:
                    raise
                completed_steps.append((step_index, step))
                self._compensate(execution_id, completed_steps, context, failure)

                if failure is error:
                    raise
                raise failure from error

            completed_steps.append((step_index, step))
            self._log_event("saga_step_completed", execution, step.name, "FORWARD")

        execution.status = SagaStatus.COMPLETED
        execution.error_reason = None
        self._session.commit()
        self._log_event("saga_completed", execution, None, None)
        return execution

    def _compensate(
        self,
        saga_id: UUID,
        completed_steps: list[tuple[int, SagaStep]],
        context: SagaContext,
        original_error: Exception,
    ) -> None:
        while completed_steps:
            failed_step_index, step = completed_steps.pop()
            execution = self._session.get(SagaExecution, saga_id)
            if execution is None:
                raise RuntimeError(f"Saga {saga_id} disappeared during compensation")

            step_log = SagaStepLog(
                saga_id=saga_id,
                step_name=step.name,
                direction=SagaStepDirection.COMPENSATE,
                status=SagaStepStatus.RUNNING,
                started_at=utc_now(),
            )
            self._session.add(step_log)
            self._session.commit()
            self._log_event("saga_compensation_started", execution, step.name, "COMPENSATE")
            step_log_id = step_log.id
            idempotency_key = self._idempotency_key(
                saga_id, step.name, SagaStepDirection.COMPENSATE
            )

            for attempt in range(1, self._compensation_max_attempts + 1):
                step_log.status = SagaStepStatus.RUNNING
                step_log.attempt_count = attempt
                step_log.completed_at = None
                self._session.commit()
                try:
                    record = self._get_or_create_idempotency_record(
                        idempotency_key,
                        saga_id,
                        step.name,
                        SagaStepDirection.COMPENSATE,
                    )
                    if record.status is SagaIdempotencyStatus.SUCCEEDED:
                        context.state.clear()
                        context.state.update(record.result_json)
                        did_compensate = record.effect_applied is not False
                    else:
                        did_compensate = step.compensate(context, idempotency_key)
                        record.status = SagaIdempotencyStatus.SUCCEEDED
                        record.result_json = dict(context.state)
                        record.effect_applied = did_compensate
                        record.succeeded_at = utc_now()
                        self._outbox.add_step_event(
                            record,
                            SagaDomainEventType.STEP_COMPENSATED,
                            {
                                **context.persisted_payload(),
                                "outcome": (
                                    "COMPENSATED" if did_compensate else "NO_OP_COMPENSATED"
                                ),
                            },
                        )

                    step_log.status = (
                        SagaStepStatus.COMPLETED
                        if did_compensate
                        else SagaStepStatus.NO_OP_COMPENSATED
                    )
                    step_log.completed_at = utc_now()
                    execution.payload_json = context.persisted_payload()
                    self._session.commit()
                except Exception as error:
                    self._session.rollback()
                    record = self._session.get(SagaIdempotencyRecord, idempotency_key)
                    execution = self._session.get(SagaExecution, saga_id)
                    step_log = self._session.get(SagaStepLog, step_log_id)
                    if execution is None or step_log is None:
                        raise RuntimeError("Saga state disappeared during compensation") from error

                    if record is not None:
                        record.status = SagaIdempotencyStatus.FAILED
                    step_log.status = SagaStepStatus.FAILED
                    step_log.attempt_count = attempt
                    step_log.completed_at = utc_now()
                    execution.error_reason = (
                        f"{original_error}; compensation for {step.name} failed: {error}"
                    )
                    execution.status = (
                        SagaStatus.COMPENSATION_FAILED
                        if attempt == self._compensation_max_attempts
                        else SagaStatus.COMPENSATING
                    )
                    dead_letter = None
                    if attempt == self._compensation_max_attempts:
                        exception_traceback = "".join(
                            traceback.format_exception(
                                type(error), error, error.__traceback__
                            )
                        )
                        dead_letter = SagaDeadLetter(
                            saga_id=saga_id,
                            failed_step_index=failed_step_index,
                            step_name=step.name,
                            exception_traceback=exception_traceback,
                            payload_json=dict(execution.payload_json),
                        )
                        self._session.add(dead_letter)
                        self._session.flush()
                        self._outbox.add_intervention_event(
                            dead_letter,
                            {
                                "saga_id": str(saga_id),
                                "failed_step_index": failed_step_index,
                                "step_name": step.name,
                                "exception_traceback": exception_traceback,
                                "payload": dict(execution.payload_json),
                            },
                        )
                    self._session.commit()
                    self._log_event(
                        "saga_compensation_failed",
                        execution,
                        step.name,
                        "COMPENSATE",
                        level=logging.WARNING,
                        details={"attempt": attempt},
                    )
                    if attempt == self._compensation_max_attempts:
                        self._log_event(
                            "saga_intervention_required",
                            execution,
                            step.name,
                            "COMPENSATE",
                            level=logging.ERROR,
                            details={
                                "attempts": attempt,
                                "reason": str(error),
                                "dead_letter_id": dead_letter.id if dead_letter else None,
                            },
                        )
                        raise SagaCompensationError(execution.error_reason) from error

                    delay = self._compensation_delay(attempt)
                    self._log_event(
                        "saga_compensation_retry_scheduled",
                        execution,
                        step.name,
                        "COMPENSATE",
                        level=logging.WARNING,
                        details={"attempt": attempt + 1, "delay_seconds": delay},
                    )
                    persisted_payload = dict(execution.payload_json)
                    state = persisted_payload.pop("_saga_state", {})
                    context.payload = persisted_payload
                    context.state.clear()
                    context.state.update(state)
                    self._compensation_sleeper(delay)
                else:
                    break

            self._log_event("saga_compensation_completed", execution, step.name, "COMPENSATE")

        execution = self._session.get(SagaExecution, saga_id)
        if execution is None:
            raise RuntimeError(f"Saga {saga_id} disappeared after compensation")
        execution.status = SagaStatus.ROLLED_BACK
        execution.error_reason = str(original_error)
        self._session.commit()
        self._log_event("saga_rolled_back", execution, None, None)

    def resume_failed_compensation(self, saga_id: UUID) -> SagaExecution:
        execution = self._session.get(SagaExecution, saga_id)
        if execution is None:
            raise SagaCompensationError(f"Saga {saga_id} does not exist")
        if execution.status is not SagaStatus.COMPENSATION_FAILED:
            raise SagaCompensationError(
                f"Saga {saga_id} is not awaiting compensation recovery"
            )

        dead_letter = self._session.scalar(
            select(SagaDeadLetter)
            .where(
                SagaDeadLetter.saga_id == saga_id,
                SagaDeadLetter.resolved_at.is_(None),
            )
            .order_by(SagaDeadLetter.id.desc())
            .limit(1)
        )
        if dead_letter is None:
            raise SagaCompensationError(f"Saga {saga_id} has no unresolved dead letter")
        if not 0 <= dead_letter.failed_step_index < len(self._steps):
            raise SagaCompensationError(
                f"Dead letter {dead_letter.id} references an invalid step index"
            )
        if self._steps[dead_letter.failed_step_index].name != dead_letter.step_name:
            raise SagaCompensationError(
                f"Dead letter {dead_letter.id} does not match the configured workflow"
            )

        payload = dict(dead_letter.payload_json)
        state = payload.pop("_saga_state", {})
        context = SagaContext(execution.correlation_id, payload, dict(state))
        execution.status = SagaStatus.COMPENSATING
        self._session.commit()
        self._log_event(
            "saga_compensation_recovery_started",
            execution,
            dead_letter.step_name,
            "COMPENSATE",
            level=logging.WARNING,
            details={"dead_letter_id": dead_letter.id},
        )

        remaining_steps = list(
            enumerate(self._steps[: dead_letter.failed_step_index + 1])
        )
        original_error = RuntimeError(execution.error_reason or "operator recovery")
        self._compensate(saga_id, remaining_steps, context, original_error)

        unresolved_dead_letters = self._session.scalars(
            select(SagaDeadLetter).where(
                SagaDeadLetter.saga_id == saga_id,
                SagaDeadLetter.resolved_at.is_(None),
            )
        ).all()
        resolved_at = utc_now()
        for item in unresolved_dead_letters:
            item.resolved_at = resolved_at
        self._session.commit()
        self._log_event("saga_compensation_recovery_completed", execution, None, None)
        return execution

    @staticmethod
    def _idempotency_key(
        saga_id: UUID,
        step_name: str,
        direction: SagaStepDirection,
    ) -> str:
        return f"{saga_id}:{step_name}:{direction.value}"

    def _get_or_create_idempotency_record(
        self,
        idempotency_key: str,
        saga_id: UUID,
        step_name: str,
        direction: SagaStepDirection,
    ) -> SagaIdempotencyRecord:
        record = self._session.get(SagaIdempotencyRecord, idempotency_key)
        if record is not None:
            if record.status is not SagaIdempotencyStatus.SUCCEEDED:
                record.status = SagaIdempotencyStatus.PENDING
            return record

        record = SagaIdempotencyRecord(
            idempotency_key=idempotency_key,
            saga_id=saga_id,
            step_name=step_name,
            direction=direction,
            status=SagaIdempotencyStatus.PENDING,
        )
        self._session.add(record)
        try:
            self._session.flush()
        except IntegrityError:
            self._session.rollback()
            record = self._session.get(SagaIdempotencyRecord, idempotency_key)
            if record is not None and record.status is SagaIdempotencyStatus.SUCCEEDED:
                return record
            raise RetryableSagaStepError(
                step_name, "idempotency key is currently being processed"
            )
        return record

    def _log_event(
        self,
        event: str,
        execution: SagaExecution,
        step_name: str | None,
        direction: str | None,
        level: int = logging.INFO,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self._logger.log(
            level,
            event,
            extra={
                "event": event,
                "saga_id": str(execution.saga_id),
                "correlation_id": execution.correlation_id,
                "workflow_type": execution.workflow_type,
                "step_name": step_name,
                "direction": direction,
                "details": dict(details or {}),
            },
        )

    def _compensation_delay(self, failed_attempt: int) -> float:
        delay_cap = self._compensation_base_delay_seconds
        for _ in range(failed_attempt - 1):
            delay_cap = min(self._compensation_max_delay_seconds, delay_cap * 2)
            if delay_cap >= self._compensation_max_delay_seconds:
                break
        return self._compensation_random(0.0, delay_cap)