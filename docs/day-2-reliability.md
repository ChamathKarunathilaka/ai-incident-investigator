# Day 2: Kafka and distributed-system reliability

Implemented on `develop` starting on 20 November 2026. The implementation and
integration-test changes were committed through `f5fafc2` on 24 November 2026.
Final packaging verification remains incomplete as described below. This report extends the
[Day 1 persistence report](day-1-persistence.md). Commits contain detailed
descriptions and verification notes; none modify `main`.

## Nine delivered improvements

| Step | Implementation | Main files |
| --- | --- | --- |
| 1 | Typed permanent validation failures; unexpected processing failures propagate | `EventEnvelopeValidator`, `InvalidEventException`, backend/observer listeners |
| 2 | Durable deduplicated intake and shared event-time windows | `PostgresBusinessEventWindow`, migration V5 |
| 3 | Configurable transient retries and confirmed consumer-specific DLT recovery | `KafkaConsumerConfiguration`, observer `ConsumerConfiguration`, Compose |
| 4 | Atomic incident state/history/lifecycle notification writes | `IncidentOutbox`, `PostgresIncidentStore`, migration V6 |
| 5 | Recoverable outbox dispatcher with stable event identities | `OutboxDispatcher` |
| 6 | Per-incident lifecycle routing and ordering; rebalance safeguards | routing validators, dispatcher query, consumer factory |
| 7 | Reliability outcome counters and live backlog metrics | `ReliabilityMetrics`, Actuator, Prometheus scrape configuration |
| 8 | Explicit single-record dead-letter inspection and replay | `tools/DeadLetterReplay`, [recovery instructions](kafka-recovery.md) |
| 9 | Real broker/database integration tests, CI outage/restart phases and this report | `KafkaPostgresReliabilityTest`, `.github/workflows/ci.yml` |

## Architecture and event flow

```mermaid
flowchart TD
    Sim[Order / Payment / Inventory publishers] --> Kafka[incident-events: 3 partitions]
    Kafka --> Backend[Backend batch listener]
    Kafka --> Observer[Event Observer record listener]
    Backend --> Validate[Envelope and key validation]
    Validate --> Inbox[(PostgreSQL business_event_inbox)]
    Inbox --> Detection[Scheduled detection from shared event-time window]
    Detection --> Tx[One database transaction]
    Tx --> State[(Incident + evidence + history)]
    Tx --> Outbox[(incident_outbox)]
    Outbox --> Worker[Locked ordered dispatcher]
    Worker -->|Kafka acknowledgment| Kafka
    Backend -->|permanent / exhausted failures| DLT1[detector-dlt]
    Observer -->|permanent / exhausted failures| DLT2[observer-dlt]
    DLT1 --> Replay[Explicit selected-record replay]
    DLT2 --> Replay
    Replay --> Kafka
```

PostgreSQL mode persists accepted business failure events before returning
success to the listener container. A crash before offset commit can redeliver
the record; event ID and source-coordinate uniqueness prevent duplicate intake.
The default memory profile retains its original volatile window.

Backend batches identify the failing record index. Permanent input failures
skip processing retries and go to a DLT; transient failures receive two retries
by default. Recovery must receive a successful Kafka acknowledgment before the
failed record can be skipped. DLT headers preserve original source coordinates.
Observer raw-string parsing preserves malformed message bytes for recovery and
retains compatibility with additional envelope fields.

Incident creation/resolution records the notification in the same transaction
as incident state and history. Dispatchers hold a row lock through a bounded
Kafka send, skip other workers' locks, and only mark delivery after acknowledgment.
Pending earlier events block later transitions for the same incident. A failed
or interrupted worker leaves recoverable work; no persistent lease cleanup is
needed because database connection loss releases row locks.

New lifecycle keys are incident IDs; business-event keys remain correlation IDs.
Correlation metadata is preserved and historical lifecycle correlation keys
remain readable. Automatic business-incident resolution is disabled when a
detector owns fewer than all topic partitions. Shared inbox reads let instances
see accepted events across partitions, but do not establish global catch-up.

## Guarantees and limitations

- **At least once, not exactly once.** A crash after Kafka acknowledgment and
  before the delivery-state commit can resend the identical event. Producer
  idempotence does not eliminate this cross-session application duplicate.
- Durable intake covers accepted supported events within the configured live
  window. Old/future events are ignored according to existing detection policy.
  Inbox rows are retained; automatic retention cleanup is not implemented.
- Exhausted transient intake failures go to the DLT. They require operator
  recovery, and replay does not rewrite timestamps to force stale events into
  live detection. Historical re-investigation is a separate feature.
- Simulator business state remains in memory and its event publication remains
  best effort. Backend outbox guarantees do not apply to simulator operations.
- Single-broker replication factor 1 provides no broker redundancy. Local
  PLAINTEXT transport and unauthenticated application endpoints are development
  configuration, not production security.
- Outbox polling holds a database connection while waiting for Kafka. The send
  wait is bounded; throughput and pool sizing need load testing. Pending events
  retry indefinitely with a fixed delay; delivered-row cleanup is not scheduled.
  A two-thread scheduler keeps outbox waits from occupying the detector's only
  scheduling thread.
- Ordering is per incident for new lifecycle events. There is no global order,
  and changing topic partitions can change key routing. Manual replay can
  arrive later than the original sequence.
- Multiple detector instances have shared accepted events but no distributed
  evaluation leader or global-resolution checkpoint. Incident updates still
  lack optimistic concurrency control. Partial partition ownership fails closed.
- Metrics are process-local attempt counters. Database-backed backlog gauges
  return NaN on database failure. No event IDs are metric labels.
- The replay tool is for the local PLAINTEXT broker. It defaults to inspection,
  preserves identity, limits replay chains, and does not repair bad payloads.

## Verification and reproducibility

Backend tests: `mvn -B -q test` from `backend`. Database tests require
`POSTGRES_TEST_URL`, `POSTGRES_TEST_USER` and `POSTGRES_TEST_PASSWORD`.
Set `KAFKA_TEST_BOOTSTRAP` to enable the real-broker reliability suite.
Use isolated test infrastructure: integration tests create dedicated topics,
modify their DLT, and update fixture notification delivery state.

The real-broker suite verifies duplicate intake, reconstructed-window recovery,
source offset advancement after DLT recovery, blocked advancement when DLT
publication fails, explicit replay deduplication, transient processing retries,
stable outbox payloads after an uncertain acknowledgment boundary, and competing
worker lock recovery.

For a real outage check, stop only the test broker and run:

```powershell
$env:KAFKA_OUTAGE_TEST = 'true'
mvn -B -q '-Dtest=KafkaPostgresReliabilityTest#brokerOutageRetainsPendingNotification' test
Remove-Item Env:KAFKA_OUTAGE_TEST
# Restart the same test broker, preserving its log data, and wait for readiness.
$env:KAFKA_RECOVERY_TEST = 'true'
mvn -B -q '-Dtest=KafkaPostgresReliabilityTest#brokerRestartDeliversRetainedNotification' test
Remove-Item Env:KAFKA_RECOVERY_TEST
```

CI runs the regular broker/database suite, stops the Kafka service for the
outage phase, restores it even after a failed step, and verifies retained-event
recovery. Local results do not prove that the new remote workflow has passed.
The simulated process-crash boundary is explicitly simulated by resetting a
delivered row; the separate broker outage/restart is an actual container stop.

Local results on 20 November 2026:

- Backend reports: 59 tests, no failures/errors, with two environment-gated
  outage phases skipped in the regular run. Both phases passed separately with
  a real test-broker stop and restart. The final replay-loop test was run in a
  targeted follow-up; the other regression results were retained.
- The six regular real-broker scenarios passed, including transient retries.
- Event Observer: six tests passed, including additional-field compatibility.
- AI service: all 107 tests passed with PostgreSQL tests enabled.
- Compose configuration and topic initialization passed. All source/DLT topics
  were verified with three partitions and replication factor 1. Event producers
  and consumers wait for `kafka-init` completion in the full stack.

The new GitHub Actions execution is not asserted by these local results.

### Packaging follow-up on 28 November 2026

Earlier backend and observer image builds completed, but the subsequent rebuild
of the final source did not complete. The 21 November attempt failed downloading
Maven dependencies. A fresh attempt on 28 November ended when the Docker build
service disconnected: `rpc error: code = Unavailable ... EOF`. A separate
PowerShell process also failed to initialize during this attempt; the cause has
not been established. These infrastructure errors do not replace the saved
passing test results, but they prevent claiming final image verification.

The packaged replay CLI previously inspected a real dead-letter record
successfully. Final backend/observer container startup, readiness, metrics and
observer dead-letter smoke checks remain pending. Retry the Dockerfiles with a
stable Docker Desktop engine, then record those results. No successful remote
CI result for the final source has been verified here.

## Progressive interview preparation

| Concept | Explanation, example and trade-off | Interview answer / practice |
| --- | --- | --- |
| Failure classification | Bad payment JSON cannot succeed unchanged; a database outage may recover. Typed failures choose retry versus DLT. Misclassification can waste attempts or quarantine recoverable work. | Why not catch every exception? Returning normally can advance offsets after failed processing. Practice: classify a schema-version mismatch. |
| Durable inbox | Save an event before listener success. A repeated event hits a unique key, including after restart. Costs storage and database traffic. | Is producer idempotence enough? It does not deduplicate application processing across restarts. Practice: what happens after DB commit but before offset commit? |
| Retry and DLT | Retry temporary failures; retain exhausted records in another topic. Confirm DLT publication before recovery succeeds. Requires operator follow-up. | Does a DLT fix a failure? It preserves failed input; the underlying problem still needs correction. Practice: what if DLT publishing also fails? |
| Transactional outbox | Save incident and notification together, like an order and its shipping request. One database transaction closes the lost-notification gap. Adds storage and a worker. | Why not just send after commit? The process can crash between commit and send. Practice: which records roll back together? |
| At-least-once dispatch | A locked worker sends stored bytes and records success. A crash can cause another worker to resend. Consumers must tolerate duplicates. | Does Kafka acknowledgment mean the DB delivery marker committed? No. Practice: identify the duplicate-delivery crash boundary. |
| Ordering and ownership | An earlier pending creation blocks resolution for that incident. Rebalance callbacks clear local catch-up confidence. Ordering can reduce throughput. | Is Kafka globally ordered? No; order is within a partition. Practice: why does correlation alone not guarantee entity ordering? |
| Observability | Fixed outcome labels count attempts; backlog age reveals stalled delivery. Gauges query the database and can be unknown during outages. | Why avoid event-ID labels? They create unbounded metric cardinality. Practice: why is NaN preferable to zero for an unavailable backlog? |
| Controlled replay | Select one DLT coordinate and keep its event ID, as when repairing a failed payment message. Replay can be late or duplicated. | Why retain event time? Rewriting it would misrepresent historical evidence. Practice: should replay generate a new event ID? |
| Failure integration tests | A real broker proves acknowledgments/offsets; a real database proves transaction/lock behavior. These tests are slower and need isolation. | Are mocks sufficient for offset guarantees? They verify calls, not broker behavior. Practice: name one failure test that requires both systems. |

## Recommended Day 3 scope

Prioritize database concurrency control, bounded incident queries, retention
policies, connection-pool/load testing and authenticated operational access.
Treat simulator transactional persistence, distributed detector coordination,
multi-broker deployment and historical replay as separately designed changes.

## Files created or modified

- .github/workflows/ci.yml
- backend/pom.xml
- backend/src/main/java/com/aiincidentinvestigator/health/ReadinessController.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/BusinessEventListener.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/BusinessEventWindow.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/EventEnvelopeValidator.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/IncidentDetectionEngine.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/IncidentOutbox.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/IncidentStore.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/InvalidEventException.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/KafkaConsumerConfiguration.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/KafkaLifecyclePublisher.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/OutboxDispatcher.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/PostgresBusinessEventWindow.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/PostgresIncidentStore.java
- backend/src/main/java/com/aiincidentinvestigator/incidents/ReliabilityMetrics.java
- backend/src/main/java/com/aiincidentinvestigator/tools/DeadLetterReplay.java
- backend/src/main/resources/application.properties
- backend/src/main/resources/db/migration/V5__create_business_event_inbox.sql
- backend/src/main/resources/db/migration/V6__create_incident_outbox.sql
- backend/src/test/java/com/aiincidentinvestigator/incidents/EventEnvelopeValidatorTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/IncidentApiTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/IncidentSchemaMigrationTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/KafkaIntegrationTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/KafkaPostgresReliabilityTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/KafkaRecoveryTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/PostgresIncidentStoreTest.java
- backend/src/test/java/com/aiincidentinvestigator/incidents/ReliabilityMetricsTest.java
- backend/src/test/java/com/aiincidentinvestigator/tools/DeadLetterReplayTest.java
- docs/day-2-reliability.md
- docs/events.md
- docs/kafka-recovery.md
- docs/README.md
- README.md
- simulated-services/docker-compose.yml
- simulated-services/event-observer/src/main/java/com/aiincidentinvestigator/simulation/observer/ConsumerConfiguration.java
- simulated-services/event-observer/src/main/java/com/aiincidentinvestigator/simulation/observer/DomainEvent.java
- simulated-services/event-observer/src/main/java/com/aiincidentinvestigator/simulation/observer/EventListener.java
- simulated-services/event-observer/src/main/java/com/aiincidentinvestigator/simulation/observer/InvalidEventException.java
- simulated-services/event-observer/src/main/resources/application.properties
- simulated-services/event-observer/src/test/java/com/aiincidentinvestigator/simulation/observer/EventListenerTest.java
- simulated-services/monitoring/prometheus.yml
