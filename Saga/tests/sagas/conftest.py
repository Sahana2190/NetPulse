from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.sagas.models import (
    Base,
    SagaIdempotencyRecord,
    SagaIdempotencyStatus,
)
from app.sagas.orchestrator import TargetOnboardingSaga


@pytest.fixture
def database_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def target_payload() -> dict[str, Any]:
    return {
        "device_id": "RTR-301",
        "name": "Branch router",
        "device_type": "router",
        "ip_address": "192.0.2.31",
        "offline_threshold_seconds": 300,
    }


@pytest.fixture
def saga_builder() -> Callable[..., TargetOnboardingSaga]:
    def build(
        session: Session,
        actions: list[str],
        fail_alert: bool = False,
        resource_state: dict[str, Any] | None = None,
        timeout_after_alert_once: bool = False,
        fail_probe_before_reservation: bool = False,
        fail_disable_alert_times: int = 0,
        failure_control: dict[str, int] | None = None,
        fail_release_probe_times: int = 0,
        release_failure_control: dict[str, int] | None = None,
        saga_options: dict[str, Any] | None = None,
    ) -> TargetOnboardingSaga:
        timeout_raised = False
        disable_alert_state = failure_control or {"remaining": fail_disable_alert_times}
        disable_alert_state.setdefault("remaining", fail_disable_alert_times)
        release_probe_state = release_failure_control or {
            "remaining": fail_release_probe_times
        }
        release_probe_state.setdefault("remaining", fail_release_probe_times)
        state = resource_state if resource_state is not None else {
            "nodes": {},
            "probe_slots": set(),
            "alert_rules": set(),
        }
        state.setdefault("idempotency_keys", [])

        def assert_outbox_registered(idempotency_key: str) -> None:
            record = session.get(SagaIdempotencyRecord, idempotency_key)
            assert record is not None
            assert record.status is SagaIdempotencyStatus.PENDING

        class FakeNodeRepository:
            def register_node(
                self, target: dict[str, Any], status: str, idempotency_key: str
            ) -> str:
                assert_outbox_registered(idempotency_key)
                assert status == "PROVISIONING"
                actions.append("register_node")
                state["idempotency_keys"].append(idempotency_key)
                node_id = target["device_id"]
                state["nodes"][node_id] = {
                    "status": status,
                    "audit_history": ["registered"],
                }
                return node_id

            def activate_node(self, node_id: str, idempotency_key: str) -> None:
                assert_outbox_registered(idempotency_key)
                actions.append("activate_node")
                state["idempotency_keys"].append(idempotency_key)
                state["nodes"][node_id]["status"] = "ACTIVE"
                state["nodes"][node_id]["audit_history"].append("activated")

            def deactivate_node(
                self,
                node_id: str | None,
                device_id: str,
                idempotency_key: str,
            ) -> bool:
                assert_outbox_registered(idempotency_key)
                actions.append("deactivate_node")
                state["idempotency_keys"].append(idempotency_key)
                target_node_id = node_id or device_id
                node = state["nodes"].get(target_node_id)
                if node is None or node["status"] == "INACTIVE":
                    return False
                node["status"] = "INACTIVE"
                node["audit_history"].append("deactivated")
                return True

        class FakeProbeAllocator:
            def assign_probe_slot(self, ip_address: str, idempotency_key: str) -> str:
                assert_outbox_registered(idempotency_key)
                actions.append("assign_probe_slot")
                state["idempotency_keys"].append(idempotency_key)
                if fail_probe_before_reservation:
                    raise RuntimeError("probe allocator timed out before reservation")
                slot_id = f"slot:{ip_address}"
                state["probe_slots"].add(slot_id)
                return slot_id

            def release_probe_slot(
                self,
                slot_id: str | None,
                ip_address: str,
                idempotency_key: str,
            ) -> bool:
                assert_outbox_registered(idempotency_key)
                actions.append("release_probe_slot")
                state["idempotency_keys"].append(idempotency_key)
                if release_probe_state["remaining"] > 0:
                    release_probe_state["remaining"] -= 1
                    raise RuntimeError("simulated database deadlock")
                target_slot_id = slot_id or f"slot:{ip_address}"
                if target_slot_id not in state["probe_slots"]:
                    return False
                state["probe_slots"].remove(target_slot_id)
                return True

        class FakeAlertRuleManager:
            alert_results: dict[str, str] = {}

            def enable_alert_rule(
                self,
                node_id: str,
                offline_threshold_seconds: int,
                idempotency_key: str,
            ) -> str:
                nonlocal timeout_raised
                assert_outbox_registered(idempotency_key)
                state["idempotency_keys"].append(idempotency_key)
                if idempotency_key in self.alert_results:
                    return self.alert_results[idempotency_key]

                actions.append("enable_alert_rule")
                if fail_alert:
                    raise RuntimeError("alert service unavailable")
                rule_id = f"rule:{node_id}:{offline_threshold_seconds}"
                state["alert_rules"].add(rule_id)
                self.alert_results[idempotency_key] = rule_id
                if timeout_after_alert_once and not timeout_raised:
                    timeout_raised = True
                    from app.sagas.steps import RetryableSagaStepError

                    raise RetryableSagaStepError(
                        "enable_alert_rule", "alert service response timed out"
                    )
                return rule_id

            def disable_alert_rule(
                self,
                rule_id: str | None,
                node_id: str,
                idempotency_key: str,
            ) -> bool:
                assert_outbox_registered(idempotency_key)
                actions.append("disable_alert_rule")
                state["idempotency_keys"].append(idempotency_key)
                if disable_alert_state["remaining"] > 0:
                    disable_alert_state["remaining"] -= 1
                    raise RuntimeError("alert service temporarily unavailable")
                target_rule_id = rule_id or next(
                    (
                        active_rule
                        for active_rule in state["alert_rules"]
                        if active_rule.startswith(f"rule:{node_id}:")
                    ),
                    None,
                )
                if target_rule_id is None or target_rule_id not in state["alert_rules"]:
                    return False
                state["alert_rules"].remove(target_rule_id)
                return True

        return TargetOnboardingSaga(
            session,
            FakeNodeRepository(),
            FakeProbeAllocator(),
            FakeAlertRuleManager(),
            **(saga_options or {}),
        )

    return build