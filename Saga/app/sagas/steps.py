from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class SagaStepError(RuntimeError):
    def __init__(self, step_name: str, message: str) -> None:
        super().__init__(f"Saga step {step_name!r} failed: {message}")
        self.step_name = step_name


class RetryableSagaStepError(SagaStepError):
    pass


@dataclass(slots=True)
class SagaContext:
    correlation_id: str
    payload: dict[str, Any]
    state: dict[str, Any] = field(default_factory=dict)

    def persisted_payload(self) -> dict[str, Any]:
        return {**self.payload, "_saga_state": dict(self.state)}


class SagaStep(Protocol):
    name: str

    def execute(self, context: SagaContext, idempotency_key: str) -> None: ...

    def compensate(self, context: SagaContext, idempotency_key: str) -> bool: ...


class NodeRepository(Protocol):
    """Node mutations must atomically deduplicate the key with the state change."""

    def register_node(
        self, target: dict[str, Any], status: str, idempotency_key: str
    ) -> str: ...

    def activate_node(self, node_id: str, idempotency_key: str) -> None: ...

    def deactivate_node(
        self,
        node_id: str | None,
        device_id: str,
        idempotency_key: str,
    ) -> bool:
        """Return False if no active node matches; retain its audit history."""
        ...


class ProbeSlotAllocator(Protocol):
    """Slot mutations must atomically deduplicate the key with the state change."""

    def assign_probe_slot(self, ip_address: str, idempotency_key: str) -> str: ...

    def release_probe_slot(
        self,
        slot_id: str | None,
        ip_address: str,
        idempotency_key: str,
    ) -> bool: ...


class AlertRuleManager(Protocol):
    """Alert mutations must atomically deduplicate the key with the state change."""

    def enable_alert_rule(
        self, node_id: str, offline_threshold_seconds: int, idempotency_key: str
    ) -> str: ...

    def disable_alert_rule(
        self,
        rule_id: str | None,
        node_id: str,
        idempotency_key: str,
    ) -> bool: ...


class RegisterNodeStep:
    name = "register_node"

    def __init__(self, repository: NodeRepository) -> None:
        self._repository = repository

    def execute(self, context: SagaContext, idempotency_key: str) -> None:
        node_id = self._repository.register_node(
            dict(context.payload), status="PROVISIONING", idempotency_key=idempotency_key
        )
        context.state["node_id"] = node_id

    def compensate(self, context: SagaContext, idempotency_key: str) -> bool:
        if context.state.get("node_deactivated"):
            return False
        deactivated = self._repository.deactivate_node(
            context.state.get("node_id"),
            device_id=context.payload["device_id"],
            idempotency_key=idempotency_key,
        )
        if deactivated:
            context.state["node_deactivated"] = True
        return deactivated


class ActivateNodeStep:
    name = "activate_node"

    def __init__(self, repository: NodeRepository) -> None:
        self._repository = repository

    def execute(self, context: SagaContext, idempotency_key: str) -> None:
        node_id = context.state["node_id"]
        self._repository.activate_node(node_id, idempotency_key=idempotency_key)
        context.state["node_active"] = True

    def compensate(self, context: SagaContext, idempotency_key: str) -> bool:
        if context.state.get("node_deactivated"):
            return False
        deactivated = self._repository.deactivate_node(
            context.state.get("node_id"),
            device_id=context.payload["device_id"],
            idempotency_key=idempotency_key,
        )
        if deactivated:
            context.state["node_active"] = False
            context.state["node_deactivated"] = True
        return deactivated


class AssignProbeSlotStep:
    name = "assign_probe_slot"

    def __init__(self, allocator: ProbeSlotAllocator) -> None:
        self._allocator = allocator

    def execute(self, context: SagaContext, idempotency_key: str) -> None:
        ip_address = context.payload["ip_address"]
        slot_id = self._allocator.assign_probe_slot(
            ip_address, idempotency_key=idempotency_key
        )
        context.state["probe_slot_id"] = slot_id

    def compensate(self, context: SagaContext, idempotency_key: str) -> bool:
        released = self._allocator.release_probe_slot(
            context.state.get("probe_slot_id"),
            ip_address=context.payload["ip_address"],
            idempotency_key=idempotency_key,
        )
        if released:
            context.state.pop("probe_slot_id", None)
        return released


class EnableAlertRuleStep:
    name = "enable_alert_rule"

    def __init__(self, manager: AlertRuleManager) -> None:
        self._manager = manager

    def execute(self, context: SagaContext, idempotency_key: str) -> None:
        node_id = context.state["node_id"]
        threshold = context.payload.get("offline_threshold_seconds", 300)
        if not isinstance(threshold, int) or threshold <= 0:
            raise ValueError("offline_threshold_seconds must be a positive integer")
        rule_id = self._manager.enable_alert_rule(
            node_id, threshold, idempotency_key=idempotency_key
        )
        context.state["alert_rule_id"] = rule_id

    def compensate(self, context: SagaContext, idempotency_key: str) -> bool:
        node_id = context.state.get("node_id", context.payload["device_id"])
        disabled = self._manager.disable_alert_rule(
            context.state.get("alert_rule_id"),
            node_id=node_id,
            idempotency_key=idempotency_key,
        )
        if disabled:
            context.state.pop("alert_rule_id", None)
        return disabled