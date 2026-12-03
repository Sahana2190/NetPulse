from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum as SqlEnum, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class SagaStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPENSATING = "COMPENSATING"
    COMPENSATION_FAILED = "COMPENSATION_FAILED"
    DEAD_LETTERED = "DEAD_LETTERED"
    COMPLETED = "COMPLETED"
    ROLLED_BACK = "ROLLED_BACK"


class SagaStepDirection(str, Enum):
    FORWARD = "FORWARD"
    COMPENSATE = "COMPENSATE"


class SagaStepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    NO_OP_COMPENSATED = "NO_OP_COMPENSATED"
    FAILED = "FAILED"


class SagaOutboxStatus(str, Enum):
    PENDING = "PENDING"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class SagaIdempotencyStatus(str, Enum):
    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class SagaDomainEventType(str, Enum):
    STEP_COMPLETED = "StepCompleted"
    STEP_COMPENSATED = "StepCompensated"
    INTERVENTION_REQUIRED = "SagaInterventionRequired"


def _enum_values(enum_type: type[Enum]) -> list[str]:
    return [member.value for member in enum_type]


class SagaExecution(Base):
    __tablename__ = "saga_executions"

    saga_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    correlation_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    workflow_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    status: Mapped[SagaStatus] = mapped_column(
        SqlEnum(
            SagaStatus,
            name="saga_execution_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SagaStatus.PENDING,
    )
    current_step_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    step_logs: Mapped[list[SagaStepLog]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="SagaStepLog.id",
    )


class SagaDeadLetter(Base):
    __tablename__ = "saga_dead_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    saga_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("saga_executions.saga_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    failed_step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    exception_traceback: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SagaStepLog(Base):
    __tablename__ = "saga_step_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    saga_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("saga_executions.saga_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    direction: Mapped[SagaStepDirection] = mapped_column(
        SqlEnum(
            SagaStepDirection,
            name="saga_step_direction",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    status: Mapped[SagaStepStatus] = mapped_column(
        SqlEnum(
            SagaStepStatus,
            name="saga_step_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SagaStepStatus.PENDING,
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    execution: Mapped[SagaExecution] = relationship(back_populates="step_logs")


class SagaIdempotencyRecord(Base):
    __tablename__ = "saga_idempotency_records"

    idempotency_key: Mapped[str] = mapped_column(String(512), primary_key=True)
    saga_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("saga_executions.saga_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    direction: Mapped[SagaStepDirection] = mapped_column(
        SqlEnum(
            SagaStepDirection,
            name="saga_idempotency_direction",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    status: Mapped[SagaIdempotencyStatus] = mapped_column(
        SqlEnum(
            SagaIdempotencyStatus,
            name="saga_idempotency_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SagaIdempotencyStatus.PENDING,
        index=True,
    )
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    effect_applied: Mapped[bool | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SagaOutboxMessage(Base):
    __tablename__ = "saga_outbox"

    idempotency_key: Mapped[str] = mapped_column(
        String(512),
        primary_key=True,
    )
    saga_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("saga_executions.saga_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    event_type: Mapped[SagaDomainEventType] = mapped_column(
        SqlEnum(
            SagaDomainEventType,
            name="saga_outbox_event_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    direction: Mapped[SagaStepDirection] = mapped_column(
        SqlEnum(
            SagaStepDirection,
            name="saga_outbox_direction",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[SagaOutboxStatus] = mapped_column(
        SqlEnum(
            SagaOutboxStatus,
            name="saga_outbox_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SagaOutboxStatus.PENDING,
        index=True,
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)