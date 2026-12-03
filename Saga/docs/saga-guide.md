# NetPulse Saga Guide

This guide describes the Saga workflows in `app/sagas`, from request handling through successful completion, rollback, and operator recovery. There are two different coordination styles:

- **Target onboarding** is an orchestrated Saga. `TargetOnboardingSaga` owns the step order and compensation sequence.
- **Offline alert escalation** is a choreographed flow. Services subscribe to domain events and publish the next event without a central workflow coordinator.

## Modules at a Glance

| Module | Responsibility |
| --- | --- |
| `app/sagas/orchestrator.py` | Runs target onboarding, persists execution progress, retries compensations, writes dead letters, and exposes operator recovery. |
| `app/sagas/steps.py` | Defines step contracts, service/repository protocols, execution context, and concrete onboarding steps. |
| `app/sagas/choreography.py` | Defines typed alert events, the event-bus protocol, its in-memory implementation, and incident/notification subscribers. |
| `app/sagas/models.py` | SQLAlchemy models and enums for executions, step logs, idempotency records, outbox messages, and dead letters. |
| `app/sagas/outbox.py` | Persists step events and high-priority intervention events in the SQL outbox. |

## Target Onboarding Saga

The onboarding workflow registers a target, allocates a probe slot, enables an offline alert rule, and activates the node. The steps run in order; compensations run in reverse order.

```mermaid
flowchart TD
    A[Onboarding request] --> B[Create or load SagaExecution]
    B --> C[Register node]
    C --> D[Assign probe slot]
    D --> E[Enable alert rule]
    E --> F[Activate node]
    F --> G[COMPLETED]
    C -. non-retryable failure .-> H[Compensate failed/current step]
    D -. non-retryable failure .-> H
    E -. non-retryable failure .-> H
    F -. non-retryable failure .-> H
    H --> I[Retry compensation up to 3 attempts]
    I -->|all compensations succeed| J[ROLLED_BACK]
    I -->|one compensation exhausts retries| K[COMPENSATION_FAILED]
    K --> L[Persist SagaDeadLetter and intervention outbox event]
    L --> M[Operator fixes dependency]
    M --> N[resume_failed_compensation saga_id]
    N --> O[Retry exact failed compensation]
    O --> P[Compensate earlier completed steps]
    P -->|success| J
    P -->|failure| K
```

### Execution and rollback

`TargetOnboardingSaga.execute(target, correlation_id, saga_id=None)` creates a UUID when one is not supplied. Supplying the same `saga_id` lets a caller resume an execution after a retryable forward-step error. A completed Saga with that ID returns its existing execution; other terminal or compensating states are rejected by `execute`.

The configured forward steps are:

| Index | Step | Effect | Compensation |
| ---: | --- | --- | --- |
| 0 | `register_node` | Creates the node in provisioning state and stores `node_id`. | Deactivates the node while retaining audit history. |
| 1 | `assign_probe_slot` | Allocates a probe slot and stores `probe_slot_id`. | Releases the allocated slot; an absent reservation is a successful no-op. |
| 2 | `enable_alert_rule` | Enables the offline rule and stores `alert_rule_id`. | Disables the rule; an absent rule is a successful no-op. |
| 3 | `activate_node` | Activates the registered node. | Deactivates the node. |

After every successful step, the orchestrator saves the execution payload and state, updates the step log, records an idempotency result, and queues a `StepCompleted` outbox row. A non-retryable forward failure starts compensation, including the step that raised the failure; therefore compensations must be idempotent and safe when the effect did not happen. Compensation runs in last-in, first-out order.

`SagaContext` separates the original request payload from mutable state created by completed steps. Its persisted form stores step state under `_saga_state`, allowing a later execution to reconstruct the context.

## Idempotency and Outbox

Each forward or compensation effect receives an idempotency key with this shape:

```text
<saga UUID>:<step name>:<FORWARD|COMPENSATE>
```

`SagaIdempotencyRecord` stores whether the effect is pending, succeeded, or failed, plus the resulting state. The downstream repository/manager must atomically deduplicate this key with its resource mutation; the in-process Saga cannot make a remote service call and its local SQL transaction one atomic transaction.

Successful effects queue a corresponding `StepCompleted` or `StepCompensated` message in `saga_outbox`. The intervention event is stored as `SagaInterventionRequired` with priority `100`. The repository in this project persists pending rows; a separate relay/worker is required to publish those rows to an external broker. The offline-alert `InMemoryEventBus` is synchronous and is not currently connected to this SQL outbox.

## Compensation Retries and Dead-Letter Recovery

Compensation attempts are bounded to between one and three total attempts (three by default). After a failed attempt, the delay is full jitter in the range from zero to the capped exponential delay:

```text
cap(attempt) = min(max_delay, base_delay * 2^(attempt - 1))
delay = random(0, cap(attempt))
```

No delay is scheduled after the final attempt. The constructor accepts retry settings and injectable sleep/random functions; tests use those hooks to avoid real waits and make delays deterministic. `SagaStepLog.attempt_count` records the latest attempt.

When a compensation exhausts its attempts, the orchestrator commits all of the following together:

1. Sets the execution status to `COMPENSATION_FAILED` and records an error reason.
2. Adds a `SagaDeadLetter` containing the failed step index/name, formatted exception traceback, payload snapshot, and creation time.
3. Adds a pending `SagaInterventionRequired` outbox message with the dead-letter information and high priority.

It also emits an error-level `saga_intervention_required` log and raises `SagaCompensationError`. The dead-letter row and outbox event remain available for investigation even if the caller exits.

### Operator recovery

First repair or restore the dependency responsible for the failure. Then call the method on a `TargetOnboardingSaga` instance configured with the same workflow dependencies:

```python
execution = saga.resume_failed_compensation(saga_id)
```

The method accepts only an execution in `COMPENSATION_FAILED` with an unresolved dead letter. It validates that the stored step index still points to the same configured step, rebuilds the context from the dead-letter payload, retries that exact failed compensation, then runs the remaining earlier compensations in reverse order. A successful recovery ends in `ROLLED_BACK` and marks unresolved dead letters as resolved. If recovery exhausts its own configured retry attempts, it writes another dead letter and raises `SagaCompensationError`; the newest unresolved record becomes the next recovery point.

This is a Python service method, not a standalone command-line executable. A production operator CLI can call it after loading the Saga and its dependencies. Production schema migrations must add the new dead-letter table, outbox priority column, and status/event enum values before deploying the code.

## Offline Alert Choreography

Alert escalation uses typed Pydantic events derived from `EventEnvelope`. Every event carries `event_id`, `correlation_id`, `causation_id`, and `timestamp`. The root `ProbeMarkedOffline` has no parent causation ID; each downstream event copies the correlation ID and points its causation ID at the triggering event's ID.

```mermaid
sequenceDiagram
    participant Probe
    participant Bus as EventBus
    participant Incident as IncidentService
    participant Notify as NotificationService
    participant Store as Incident repository
    participant Gateway as Webhook/email gateway

    Probe->>Bus: ProbeMarkedOffline
    Bus->>Incident: ProbeMarkedOffline
    Incident->>Store: create_incident
    Incident->>Bus: IncidentOpened (causation = offline event ID)
    Bus->>Notify: IncidentOpened
    loop Up to max_attempts
        Notify->>Gateway: dispatch notification
    end
    alt Notification succeeds
        Notify->>Bus: EscalationNotified (causation = incident event ID)
    else All notification attempts fail
        Notify->>Bus: EscalationFailed (causation = incident event ID)
        Bus->>Incident: EscalationFailed
        Incident->>Store: mark undelivered and roll back auto-paging
    end
```

`EventBus` is a protocol so another transport can replace the in-memory implementation. `IncidentService` reacts to `ProbeMarkedOffline` and `EscalationFailed`; `NotificationService` reacts to `IncidentOpened` and emits either `EscalationNotified` or `EscalationFailed` after its configured number of attempts. `IncidentService` deduplicates compensation by `EscalationFailed.event_id` in memory and clears the marker if its compensation handler raises, allowing a retry.

Because this deduplication set and the current event bus are in memory, they do not provide cross-process or restart-safe delivery guarantees. A broker-backed deployment should use durable consumer deduplication keyed by event ID, plus an outbox relay, before relying on this flow across service boundaries.

## Status and Observability

`SagaExecution.status` indicates overall progress. Common transitions are `PENDING -> RUNNING -> COMPLETED`, `RUNNING -> COMPENSATING -> ROLLED_BACK`, or `COMPENSATING -> COMPENSATION_FAILED`. Step logs separately record `FORWARD` and `COMPENSATE` directions, attempt count, and terminal step status. Structured orchestrator log records include Saga ID, correlation ID, workflow, step name, direction, and relevant retry/dead-letter details.

Use the Saga ID to inspect `saga_executions`, `saga_step_logs`, `saga_idempotency_records`, `saga_outbox`, and `saga_dead_letters`. Keep the correlation ID when tracing a request across service events.

## Running Tests

Install the declared dependencies from the repository root, then run the Saga tests:

```bash
python -m pip install -r requirements.txt
pytest tests/sagas -v
```

The test fixtures create an in-memory SQLite database and inject fake service dependencies. Coverage includes successful onboarding, idempotent replay, no-op compensation, compensation retry/backoff, DLQ creation, intervention event persistence, operator recovery, event lineage, and duplicate failure-event handling.