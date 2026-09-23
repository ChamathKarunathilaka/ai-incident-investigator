# Step 3 verification - Kafka event infrastructure

Verified on 2026-09-23. Java 21.0.10, Maven 3.9.12, Python 3.12.10,
Spring Boot 3.5.16 (unchanged), Spring Kafka 3.3.16, Kafka client 3.9.2,
and the official apache/kafka:4.2.0 Docker image were used.
Docker Desktop ran Linux containers; no ZooKeeper was used.

## Results

| Check | Result |
| --- | --- |
| Maven builds | PASS - all five simulator/observer projects |
| Automated tests | PASS - 47 tests, zero failures/errors/skips |
| Kafka startup and Admin API | PASS |
| Topic creation | PASS - incident-events, 3 partitions, replication factor 1 |
| Actual producer delivery | PASS - independently read broker records |
| Actual consumer delivery | PASS - observer received matching event IDs |
| JSON metadata and correlation | PASS - supplied and generated HTTP IDs |
| Successful order | PASS - existing HTTP workflow and four domain events |
| Payment failure | PASS - compensation and five domain events |
| Inventory failure | PASS - three domain events, no payment event |
| Broker outage | PASS - fresh services started, HTTP order succeeded, send failures logged |
| Step 3 live verification | PASS - 41 checks including outage test |
| Step 2 live regression | PASS - 33 checks with Kafka stopped |

### Automated test counts

| Project | Tests |
| --- | ---: |
| user-service | 4 |
| inventory-service | 10 |
| payment-service | 15 |
| order-service | 15 |
| event-observer | 3 |
| Total | 47 |

Existing business tests use a mocked event publisher. New publisher tests cover
metadata, JSON serialization, capture of request correlation before asynchronous
dispatch, acknowledgement logging, synchronous/asynchronous failure logging,
queue rejection, explicit disabling and non-HTTP correlation generation.

Payment HTTP tests exercise the actual event publisher with a mocked KafkaTemplate,
including generated correlation IDs and broker failure without HTTP rejection.
Observer tests cover JSON deserialization, ignored producer class headers,
valid envelope logging, invalid envelope/key rejection and malformed JSON.
No automated Maven tests require Docker or a manually running Kafka broker.

## Real broker evidence

Executed:

```powershell
cd simulated-services
docker compose config --quiet
docker compose up -d
docker compose ps -a
docker compose logs kafka-init
cd ..
python simulated-services/scripts/verify_step3.py --check-outage
```

Kafka became healthy and kafka-init exited with code 0 after creating the topic.
The script started User, Order, Inventory, Payment and Event Observer locally.

It compared actual broker JSON from kafka-console-consumer with EVENT_RECEIVED
logs from the independent Spring Kafka observer. Matching event IDs demonstrate
that both the broker and consumer were actually exercised.

Scenarios used separate correlation IDs:

1. Successful order: OrderCreated, InventoryReserved, PaymentProcessed, OrderCompleted.
2. Successful order without an incoming correlation header: same events, with the
   generated response correlation ID preserved throughout.
3. Forced payment failure: OrderCreated, InventoryReserved, PaymentFailed,
   InventoryReleased, OrderRejected; inventory returned to its prior value.
4. Insufficient inventory: OrderCreated, InventoryReservationFailed, OrderRejected.

All 16 workflow events were read from the broker and matched to observer receipts.
Metadata, payload shape, entity linkage, partition key behavior, and business
sequence reconstructed from local timestamps were checked. Cross-producer broker
arrival order is not claimed to be globally ordered.

With the broker deliberately stopped, fresh producer applications still started
and completed an HTTP order. All four publication attempts logged
EVENT_PUBLISH_FAILED with the original correlation ID. No corresponding
EVENT_RECEIVED log was present. Kafka was restored by the script and subsequently
shut down using Compose.

Step 3 logs and the raw broker record capture:
`C:\Users\User\AppData\Local\Temp\ai-investigator-step3-xbfnl_w6`

## Step 2 regression with Kafka unavailable

After `docker compose down`, executed:

```powershell
python simulated-services/scripts/verify_step2.py
```

All 33 existing live checks passed: health, User APIs, Inventory APIs, Payment APIs,
Order APIs, quantity validation, exhaustion, repeat-safe release, forced failure,
latency, deterministic failure rate, real HTTP payment timeout, rollback and logs.
No Step 2 endpoint contract changed.

Regression logs:
`C:\Users\User\AppData\Local\Temp\ai-investigator-step2-93s34c2b`

## Reproduce and clean up

Build each project with `mvn.cmd -B -ntp -f simulated-services/<project>/pom.xml package`
for user-service, inventory-service, payment-service, order-service and event-observer.
On macOS/Linux use `mvn`.

Start Docker Desktop, then Kafka as shown above. Stop any manually running Java
services before running verification. The Step 3 script requires the real local
broker and fails instead of skipping unavailable Kafka/consumer checks.

Use `--base-port 9082` for the five Java ports if defaults are occupied. Kafka
remains at localhost:9092. Without `--check-outage`, the outage scenario is
explicitly reported as skipped; all real delivery checks still run.

Both verification scripts stop their own Java processes in finally blocks.
Step 3 leaves Kafka running (and restores it after the optional outage), so run
`docker compose down` from simulated-services afterward. The Kafka data volume
is retained; no reset of retained messages or offsets is performed.

## Scope and limitations

Publication is best effort. No durable outbox, transactional coupling, application
reconciliation, production authentication, dead-letter queue or consumer
deduplication is implemented. Broker/client idempotence is not an exactly-once
business guarantee. Consumer processing can be repeated after a restart.
Malformed records are logged and skipped. Health is liveness, not broker readiness.

Only Kafka is containerized. Kafka is an event stream alongside HTTP; it does not
replace the synchronous order workflow. No Step 4 work or Git commit was performed.
See [event contract](events.md) and [simulator guide](../simulated-services/README.md).
