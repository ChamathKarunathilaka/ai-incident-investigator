# Kafka event contract - Step 3

Kafka is the shared event stream for incident detection and investigation evidence. An event describes
a business action that already occurred. Order still calls Inventory and Payment
over HTTP; Kafka does not execute or coordinate the order workflow.

## Broker and topic

| Item | Configuration |
| --- | --- |
| Local image | apache/kafka:4.2.0, one combined broker/controller in KRaft mode |
| Host bootstrap address | localhost:9092 (published on loopback only) |
| Docker network address | kafka:19092 |
| Controller listener | kafka:29093, internal only |
| Topic | incident-events |
| Partitions | 3 |
| Replication factor | 1 (one local broker) |
| Producer key | correlationId |
| Producers | Order, Inventory, Payment |
| Consumer | Event Observer, default group event-observer-v1 |
| Retention | 24 hours (Kafka cleanup is periodic) |

Compose's one-shot kafka-init service creates the topic idempotently after broker
health passes. Auto topic creation is disabled. Application startup does not
depend on an admin connection to Kafka.

A partition is one ordered log inside a topic. Matching correlation keys go to the
same partition. Kafka orders records as they arrive there; independent producers
publish asynchronously, so **arrival order is not a global business-action order**.
Use event timestamps, entity IDs and correlation IDs to reconstruct the local
workflow. Clock synchronization would matter across multiple hosts.

A consumer group records its progress (offsets). Restarting the default observer
resumes its offsets. A new group reads from the earliest retained records.

## JSON envelope, schema version 1

```json
{
  "schemaVersion": 1,
  "eventId": "52b46952-733c-4ea0-80e5-59c660a6d705",
  "eventType": "OrderCompleted",
  "timestamp": "2026-09-23T03:00:00Z",
  "correlationId": "demo-order-001",
  "serviceName": "order-service",
  "entityId": "ca2fda7e-59c7-4734-b5fb-a6e3a097bbfb",
  "data": {
    "userId": "fa40800a-9a67-4310-9361-8a11db534008",
    "productId": "SKU-001",
    "quantity": 2,
    "amount": 25.00,
    "status": "COMPLETED",
    "inventoryStatus": "RESERVED",
    "paymentId": "b8ac8889-b6bf-45e4-a43a-070b61ca65cd"
  }
}
```

- eventId is a new UUID for each event attempt, useful for recognizing redelivery.
- timestamp is the UTC business-event creation time, captured before asynchronous dispatch.
- correlationId is captured from the existing request MDC before leaving its thread.
  Supplied valid X-Correlation-ID values are preserved. HTTP requests without one
  retain Step 2's generated UUID behavior. A non-HTTP caller also gets a fallback UUID.
- serviceName identifies the producer, not the observer.
- entityId identifies the order, reservation or payment described below.
- data holds domain fields only. No stack traces, names, email addresses, card
  details or secrets are placed in events.
- schemaVersion supports explicit future contract changes; the observer accepts version 1.

## Event types

| Event | Producer | entityId | Important data |
| --- | --- | --- | --- |
| OrderCreated | Order | Order UUID | userId, productId, quantity, total amount |
| OrderCompleted | Order | Order UUID | Request fields, status, inventoryStatus, paymentId |
| OrderRejected | Order | Order UUID | Request fields, status, inventoryStatus, failureCode |
| OrderReviewRequired | Order | Order UUID | Uncertain outcome or failed compensation; failureCode |
| InventoryReserved | Inventory | Reservation UUID | reservationId, productId, quantity, availableQuantity |
| InventoryReservationFailed | Inventory | Reservation UUID | reservationId, productId, quantity, safe reason code |
| InventoryReleased | Inventory | Reservation UUID | reservationId, productId, quantity, availableQuantity |
| PaymentProcessed | Payment | Payment UUID | orderId, userId, amount, status SUCCEEDED |
| PaymentFailed | Payment | Payment UUID | orderId and status FAILED; interrupted processing uses INTERRUPTED and a reason code |

For order workflows, the reservation UUID equals the order UUID. Payment data
contains orderId so investigators can connect the payment entity to its order.

Inventory emits reservation failures for unknown products, insufficient stock and
reservation conflicts. DTO/JSON validation failures do not create domain events.
Repeated successful reserve/release calls for the same reservation do not emit
another state-transition event. Payment interruptions do not create a stored
payment record; their event describes the interrupted attempt.

Expected business sequences:

- Success: OrderCreated -> InventoryReserved -> PaymentProcessed -> OrderCompleted.
- Payment rejection: OrderCreated -> InventoryReserved -> PaymentFailed ->
  InventoryReleased -> OrderRejected.
- Inventory rejection: OrderCreated -> InventoryReservationFailed -> OrderRejected.
- Uncertain payment outcome: OrderReviewRequired, not a fabricated OrderRejected.
  A delayed payment may subsequently emit PaymentProcessed after the caller times out.

## Publication and outage behavior

In PostgreSQL mode, the backend now writes `IncidentDetected` and
`IncidentResolved` notifications to `incident_app.incident_outbox` in the same
transaction as incident state and history. Each transition has a stable event
ID and revision. Duplicate create/resolution calls do not enqueue another
transition. The detection engine uses the stored incident returned by create.
The asynchronous memory-mode publisher is bypassed in PostgreSQL mode; a
`OutboxDispatcher` dispatches pending rows in bounded polls, holding a PostgreSQL
row lock through a bounded Kafka acknowledgment wait. Failed sends remain
pending with a five-second retry delay. Other workers skip locked rows; a crash
releases the connection lock so another worker can retry. A crash after broker
acknowledgment but before the database update may deliver a duplicate, using the
same event ID and payload. `OUTBOX_ENABLED` defaults to detection enabled;
`OUTBOX_POLL_MS` defaults to 1000. Simulator
publication described below remains best effort.

Each producer has a small local EventPublisher reused by its business actions.
The envelope/publisher code is intentionally duplicated across three independent
projects; there is no shared build dependency. Keep envelope changes consistent
with this contract and the observer DTO.

Spring Boot 3.5.16 manages Spring Kafka 3.3.16 and Kafka clients 3.9.2. No
dependency versions were overridden. Spring's JsonSerializer writes JSON without
Java type headers. The observer now receives raw strings and decodes its own
envelope class with Jackson, so dead-letter recovery can retain the original
payload even when JSON parsing fails. Producer Java class headers are not used.

HTTP threads enqueue events to a single-worker executor with capacity 100.
Queue saturation logs EVENT_PUBLISH_FAILED; work is not run on the caller thread.
The worker calls KafkaTemplate with bounded metadata/buffer waits (1000 ms),
request timeout (1000 ms) and delivery timeout (5000 ms).
Kafka client idempotence and acks=all are enabled. Built-in retries remain within
that delivery deadline; there is no application retry/reconciliation framework.

EVENT_PUBLISHED means Kafka acknowledged that event, including partition/offset.
EVENT_PUBLISH_FAILED records eventId, eventType, entityId and original correlationId,
even when its callback runs after the HTTP request finishes.
EVENT_PUBLISH_DISABLED is explicit when EVENTS_ENABLED=false.
HTTP success describes the business operation, not guaranteed event delivery.

This is **best-effort publication**, not a durable outbox or atomic database/Kafka
transaction. Events can be lost on process exit, queue overflow or exhausted send
deadlines; no replay of failed attempts is implemented. Idempotence does not make
business operations exactly-once. In-memory business state still resets on restart.

## Consumption

New lifecycle events use incident ID as the Kafka key. Correlation remains in
the payload; consumers also accept historical correlation-keyed lifecycle
records. Business events retain correlation keys. The outbox only dispatches
an incident's earliest undelivered transition, so delayed creation cannot be
overtaken by resolution. This is per-incident ordering, not a global total order.
Rebalance assignment/revocation/loss clears backend caught-up confidence.
Automatic resolution requires one detector to own all topic partitions and to
confirm progress on them; split assignments fail closed. Shared inbox reads
support detection across instances, but global resolution coordination remains
future work.

Event Observer uses a real @KafkaListener and logs EVENT_RECEIVED after
deserialization and envelope/key validation. Logs include eventId, eventType,
eventTimestamp, sourceService, entityId, correlationId, data, topic, partition
and offset. No incident detection, inference or aggregation is performed.

Automatic offset commits are disabled; record acknowledgments commit after
listener processing. Redelivery is possible. The observer does not deduplicate.

Permanent validation failures go directly to the consumer-specific DLT.
Other failures get two retries, one second apart, before DLT recovery. Configure
`KAFKA_RETRY_ATTEMPTS`, `KAFKA_RETRY_DELAY_MS`, and `KAFKA_DLT_TOPIC` per service.
Compose provisions three-partition `incident-events.detector-dlt` and
`incident-events.observer-dlt`. DLT publication must be acknowledged; a failed
publication throws and leaves the source record eligible for redelivery.
DLT headers retain source coordinates and exception metadata. Backend batch
failures identify the failed record index so later records are not skipped.
A malformed record may have no trustworthy correlation ID. Broker disconnect/reconnect
messages come from the Kafka client. /actuator/health reports process liveness,
not proof of broker connectivity.

## Configuration

[Dead-letter recovery](kafka-recovery.md) documents explicit inspection and
single-record replay, preserved event identities and timestamp limitations.

### Reliability metrics

The backend exposes `/actuator/prometheus`, scraped by the additive
`incident-backend` Prometheus job. `investigator_events_total{outcome=...}`
counts accepted, duplicate, rejected, processing_failed, delivered, unconfirmed,
recovered, and recovery_failed outcomes. These are process-local counters and
attempts can be counted again after redelivery. Outbox pending count and oldest
pending age are live database gauges: `investigator_outbox_pending` and
`investigator_outbox_oldest_seconds`. Database failures produce NaN instead of
a misleading zero. No event, entity, or correlation IDs are metric labels.
Inspect backlog age during broker outages and recovery failures during DLT
outages. Readiness also checks the inbox and outbox schema.

### Day 2: validation and failure classification

In the `postgres` profile, `PostgresBusinessEventWindow` persists accepted
business failure events before the listener returns. The inbox deduplicates
event IDs and Kafka source coordinates and queries a shared event-time window.
Reconstructing the window after restart retains events already committed in
Kafka. Memory mode retains its original behavior. Expired inbox records are
excluded from detection but currently retained for diagnosis; retention cleanup
is an operational follow-up. This does not make scheduled incident evaluation
atomic with Kafka offsets, nor does it recover events never accepted before
their detection window expires.

The backend's `EventEnvelopeValidator` checks schema version 1, event ID,
timestamp, nonblank event type/service/entity, nonnull data, and a correlation
ID matching `[A-Za-z0-9._:-]{1,128}`. Kafka keys must match correlation IDs.
The Event Observer applies the same envelope rules through Bean Validation.
Unknown nonblank event types remain valid; detector routing ignores events it
does not use. Old and future timestamps remain window-policy decisions rather
than malformed envelopes.

Both consumers identify permanent envelope failures with `InvalidEventException`.
The backend also classifies malformed JSON and null payloads as permanent input
failures. These propagate for dead-letter recovery. Unexpected runtime
processing failures propagate from the listener to the container, and invalidate
the detector's caught-up confidence. They are not logged as invalid input.
The consumers use Spring Kafka `DefaultErrorHandler` and
`DeadLetterPublishingRecoverer`; broker integration tests are a later Day 2 gate.

Teaching example: a malformed payment event will fail again on every retry;
a database outage may disappear after recovery. Distinguishing those failures
lets later retry policies avoid wasting attempts on data that cannot succeed.
Typed failures improve diagnosis but require an explicit recovery policy.

Interview question: why not catch every exception and return? Returning normally
can let the consumer advance offsets even though processing failed. Propagating
unexpected failures allows the listener container to apply its error policy.
Practice: which failure should be retried, an unsupported schema version or a
temporary database connection failure, and why?

| Variable | Applies to | Default |
| --- | --- | --- |
| KAFKA_BOOTSTRAP_SERVERS | Three producers and observer | localhost:9092 |
| KAFKA_EVENT_TOPIC | Three producers and observer | incident-events |
| EVENTS_ENABLED | Three producers | true |
| KAFKA_CONSUMER_GROUP | Observer | event-observer-v1 |
| SERVER_PORT | Observer | 8086 |

Existing Step 2 variables remain unchanged. Changing a topic name requires creating
that topic yourself with suitable partitions/replication; Compose initializes only
incident-events. Changes take effect on restart. All settings are available through
Spring properties too.

## Official references

- [Apache Kafka Docker guide](https://kafka.apache.org/42/getting-started/docker/)
- [Spring Kafka 3.3 JSON serialization](https://docs.spring.io/spring-kafka/reference/3.3/kafka/serdes.html)
- [Spring Kafka asynchronous sends](https://docs.spring.io/spring-kafka/reference/3.3/kafka/sending-messages.html)

Final live checks use a unique request correlation ID and an event ID to avoid accepting an older Kafka record as evidence of a current request. Only Order, Payment and Inventory publish domain events; User Service is not a producer. See [Step 10 verification](step-10-verification.md).
