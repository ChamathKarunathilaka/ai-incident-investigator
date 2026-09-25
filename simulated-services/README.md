# Simulated microservices and fault verification

Four independent Java 21 / Spring Boot 3.5.16 / Maven applications simulate a
small commerce workflow. State is in memory and disappears when each service
restarts. No shared Java library or shared parent POM is introduced.

Step 3 adds a local Docker Compose Kafka broker and an independent Event Observer.
Step 4 adds metrics and optional Prometheus. Incident detection,
ML prediction, AI investigations, the React dashboard, Docker Compose and CI
are implemented in the wider project; durable application persistence is not.
See the root README and
[final fault verification](../docs/step-10-verification.md).

## Architecture

```mermaid
flowchart TD
    Client["HTTP client"] --> User["User Service :8082"]
    Client --> Order["Order Service :8083"]
    Order -->|"HTTP reserve / release"| Inventory["Inventory Service :8085"]
    Order -->|"HTTP process payment"| Payment["Payment Service :8084"]
    Order -.->|"Future only: user validation"| User
    Order -->|JSON events| Kafka["Kafka :9092 / incident-events"]
    Inventory -->|JSON events| Kafka
    Payment -->|JSON events| Kafka
    Kafka --> Observer["Event Observer :8086"]
```

Only Inventory and Payment are synchronous business dependencies of Order today. User IDs must be
valid UUIDs but are not checked against User Service. USER_SERVICE_URL is
intentionally not configured because there is no User HTTP call.

## Build, test and run

Prerequisites: JDK 21 and Maven 3.9+. No other services need to be running for
automated tests. Spring Boot manages validation, Actuator and JUnit dependencies.

From the repository root, build all four services in PowerShell:

```powershell
foreach ($service in @("user", "inventory", "payment", "order")) {
    mvn.cmd -B -ntp -f "simulated-services/$service-service/pom.xml" package
    if ($LASTEXITCODE -ne 0) { throw "Build failed: $service" }
}
```

Open four terminals at the repository root:

```powershell
# Terminal 1
mvn.cmd -f simulated-services/user-service/pom.xml spring-boot:run

# Terminal 2
mvn.cmd -f simulated-services/inventory-service/pom.xml spring-boot:run

# Terminal 3
mvn.cmd -f simulated-services/payment-service/pom.xml spring-boot:run

# Terminal 4
mvn.cmd -f simulated-services/order-service/pom.xml spring-boot:run
```

Alternatively, from each service directory:
`java -jar target/<service>-service-0.1.0-SNAPSHOT.jar`.
Use `mvn` on macOS/Linux. Stop manually started servers with Ctrl+C.
To run tests only, replace `package` with `test`.

## Services and endpoints

All four simulators and Event Observer expose **GET /actuator/health**, returning HTTP 200 with
`{"status":"UP"}`. The four simulators also expose /actuator/prometheus; Event Observer exposes only health. Health is local
liveness, not downstream readiness.

| Service | Default port | Endpoints |
| --- | --- | --- |
| Event Observer | 8086 | GET /actuator/health; consumes Kafka events |
| User | 8082 | GET /api/users; GET /api/users/{id}; POST /api/users |
| Order | 8083 | POST /api/orders; GET /api/orders/{id} |
| Payment | 8084 | POST /api/payments; GET /api/payments/{id} |
| Inventory | 8085 | GET /api/inventory/{productId}; POST /api/inventory/{productId}/reserve; POST /api/inventory/{productId}/release |

### Request contracts

- User creation: `{"name":"Ada","email":"ada@example.test"}`.
  Name must be nonblank (max 100); email must be valid (max 254). Returns 201,
  a generated UUID, and a Location header. Email uniqueness is not enforced.
- Inventory starts with **SKU-001** and **SKU-002**, each with 10 units by default.
  There is no product creation endpoint in this step.
- Reserve: `{"reservationId":"<UUID>","quantity":2}`.
  The caller provides a UUID; Order uses its order ID. Returns 200 with
  reservationId, productId, quantity, status and availableQuantity.
  Repeating an active reservation with identical fields does not decrement again.
- Release: `{"reservationId":"<UUID>"}`.
  Restores the original quantity once, returning status RELEASED. Repeated release
  does not add stock again. Unknown or wrong-product reservations return 404;
  a released reservation cannot be reserved again.
- Payment: `{"orderId":"<UUID>","userId":"<UUID>","amount":25.00}`.
  Returns a stored payment with generated id, request fields and SUCCEEDED (201)
  or FAILED (422). Both outcomes have a Location header and support lookup.
- Order: `{"userId":"<UUID>","productId":"SKU-001","quantity":2,"amount":25.00}`.
  Returns a stored order with id, request fields, status, failureCode, paymentId
  and inventoryStatus. Its Location header allows lookup of failed orders too.

IDs are UUIDs except product IDs. Quantity is an integer from 1 to 1,000,000.
Amount is a positive decimal with at most 10 integer and 2 fractional digits,
representing the **total order amount**, not unit price. All amounts use one
implicit simulated currency; no real money, card data or payment provider exists.
Order product IDs allow letters, numbers, underscore and hyphen, max 64.
Unknown JSON fields and malformed/invalid requests return 400.

| Outcome | HTTP | Meaning |
| --- | --- | --- |
| Successful user/payment/order creation | 201 | Resource created |
| Successful lookup or inventory operation | 200 | Operation completed |
| Invalid input | 400 | Validation or parsing failed |
| Unknown entity/product/reservation | 404 | No matching record |
| Insufficient inventory or reservation conflict | 409 | Conflict with current stock/state |
| Failed payment; order payment rejection or invalid product | 422 | Business rejection |
| Downstream error or failed inventory compensation | 502 | Downstream operation could not be completed reliably |
| Downstream timeout | 504 | Configured wait expired |
| Unexpected local error | 500 | Safe generic response; details logged |

Validation/lookup errors use `{timestamp, code, message, correlationId}`.
Order workflow failures return the stored order representation, not a raw
downstream exception. Payment declines return the stored FAILED payment.

## Configuration

Set variables in the terminal for the specific service, then start/restart it.
Spring reads environment variables; no .env loader is installed.

| Variable | Service | Default / allowed values |
| --- | --- | --- |
| SERVER_PORT | Each | Service port above |
| SERVER_ADDRESS | Each | 127.0.0.1 |
| INVENTORY_INITIAL_STOCK | Inventory | 10 per seeded product; integer 0..1000000 |
| SIMULATED_LATENCY_MS | Payment | 0; integer 0..60000 |
| SIMULATED_FAILURE_RATE | Payment | 0; decimal 0..1 |
| SIMULATED_FORCE_FAILURE | Payment | false; true/false |
| INVENTORY_SERVICE_URL | Order | http://127.0.0.1:8085 |
| PAYMENT_SERVICE_URL | Order | http://127.0.0.1:8084 |
| DOWNSTREAM_CONNECT_TIMEOUT_MS | Order | 1000; integer 1..60000 |
| DOWNSTREAM_READ_TIMEOUT_MS | Order | 1500; integer 1..60000 |

Invalid bounded configuration fails startup. Spring command-line properties such
as `--server.port=9084` also work with `java -jar`. If a service port changes,
update the matching Order URL. Startup configuration changes require restart.

### Deliberate failure scenarios

Only **POST /api/payments** is affected by latency/rate/forced failure. Health and
GET payment lookups remain responsive. Valid requests delay before deciding the
payment outcome; invalid requests do not sleep or advance the failure sequence.

In the Payment terminal, for example:

```powershell
$env:SIMULATED_FORCE_FAILURE = "true"
mvn.cmd -f simulated-services/payment-service/pom.xml spring-boot:run
```

Stop that process before trying another scenario:

```powershell
$env:SIMULATED_FORCE_FAILURE = "false"
$env:SIMULATED_FAILURE_RATE = "0.25"
$env:SIMULATED_LATENCY_MS = "0"
mvn.cmd -f simulated-services/payment-service/pom.xml spring-boot:run
```

The rate uses a deterministic fractional accumulator, not randomness:
0.25 fails every fourth valid payment; 0 never fails; 1 always fails.
For N processed payments and rate r, the failure count is floor(N * r).
The sequence resets on Payment restart; concurrent requests are ordered when
they reach the decision, so which concurrent caller fails is not guaranteed.
Forced failure overrides the rate. Latency still applies when failure is forced.

To reproduce a timeout, use latency greater than Order's read timeout:

```powershell
# Payment terminal, after stopping its previous process:
$env:SIMULATED_FORCE_FAILURE = "false"
$env:SIMULATED_FAILURE_RATE = "0"
$env:SIMULATED_LATENCY_MS = "3000"
mvn.cmd -f simulated-services/payment-service/pom.xml spring-boot:run

# Order terminal, after stopping its previous process:
$env:DOWNSTREAM_READ_TIMEOUT_MS = "500"
mvn.cmd -f simulated-services/order-service/pom.xml spring-boot:run
```

Set latency/rate back to 0 and force failure to false, then restart Payment
to disable faults. Restore Order's read timeout to 1500 if you changed it.

For inventory exhaustion, reserve all available units or create successful orders
until availableQuantity reaches zero. Further reservations return 409.
Release a known reservation or restart Inventory to restore stock.
There is no failure switch on User, Inventory or Order.

## Example successful workflow

With all four services running at defaults:

```powershell
$headers = @{ "X-Correlation-ID" = "demo-success-001" }
$user = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8082/api/users -Headers $headers -ContentType application/json -Body '{"name":"Ada","email":"ada@example.test"}'
$body = @{ userId = $user.id; productId = "SKU-001"; quantity = 2; amount = 25.00 } | ConvertTo-Json
$order = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8083/api/orders -Headers $headers -ContentType application/json -Body $body
$order
Invoke-RestMethod "http://127.0.0.1:8083/api/orders/$($order.id)"
Invoke-RestMethod http://127.0.0.1:8085/api/inventory/SKU-001
```

Expected: HTTP 201, status COMPLETED, a paymentId, inventoryStatus RESERVED,
and SKU-001 stock decreases from 10 to 8 on a fresh run.

For an inventory failure, repeat with quantity 100; expect 409 and REJECTED.
For a payment failure, enable forced failure in the Payment terminal, restart it,
then submit another order; expect 422, PAYMENT_REJECTED and inventoryStatus
RELEASED. Stock returns to its pre-order value. PowerShell's Invoke-RestMethod
throws on non-2xx responses; inspect the HTTP body with this portable example:

```powershell
try {
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8083/api/orders -Headers @{ "X-Correlation-ID" = "demo-failure-001" } -ContentType application/json -Body $body
} catch {
    $_.ErrorDetails.Message
}
```

## Correlation and logs

Each service preserves an incoming X-Correlation-ID, or generates a UUID.
To keep headers/log fields bounded, supplied IDs must match
`[A-Za-z0-9._:-]{1,128}`; invalid IDs are replaced. Every response includes the ID,
including validation failures. Order propagates it to reserve, payment and release.

Spring Boot emits JSON console logs using its built-in Logstash format; no
Logstash server is installed. Application records contain @timestamp, level,
service (plus serviceName on the four simulators), correlationId, operation and message, plus entity IDs/status/durationMs
where relevant. Startup/framework records are not request-scoped and may omit
correlation/operation. Unexpected errors and downstream failures include exception
details in server logs; client responses are sanitized. Request bodies, user
names/emails and payment credentials are not explicitly logged by application code.

## Tests and live verification

Automated tests cover request validation, lookup, correlation headers, inventory
exhaustion/concurrency/idempotent release, payment success/forced failure,
deterministic rates and configured delay. Order tests mock HTTP responses using
MockRestServiceServer while exercising the real RestClient and workflow:
success, stock rejection, payment rejection, rollback, timeout, server errors,
malformed responses and compensation failure. No manually running service is needed.

After building the jars, stop any manually running simulators and run:

```powershell
python simulated-services/scripts/verify_step2.py
```

This optional script uses Python's standard library (already a project prerequisite).
It starts all four Java processes, checks real HTTP flows, restarts Payment under
fault settings, verifies cross-service JSON logs, and stops all owned processes
in a finally block. It refuses occupied ports; use `--base-port 9082` to check
on 9082-9085 instead. Log files remain in a printed temporary directory.
See [verification results](../docs/step-2-verification.md).

## Deliberate limitations

- In-memory stores are process-local, unbounded, and reset independently on restart.
  This is a local simulator, not a production commerce/payment implementation.
- No authentication, persistence, business-operation retries, refund API, reconciliation job, or
  distributed transaction is implemented.
- Order does not validate user existence, product pricing or currency conversion.
- Duplicate order/payment POSTs create new records; they are not idempotent.
  Inventory reservation and release are idempotent for the same active reservation.
- Payment timeout/5xx is an **uncertain payment outcome**, not proof of rejection.
  Order attempts stock release and returns REVIEW_REQUIRED (504 for timeout,
  502 otherwise). Payment may complete later; no refund or reconciliation occurs.
- If inventory reservation times out or has an uncertain result, Order returns
  REVIEW_REQUIRED / INVENTORY_UNCERTAIN without paying. A reservation may remain;
  use the order ID to inspect logs and release it manually once its outcome is known.
- A failed release returns REVIEW_REQUIRED / INVENTORY_RELEASE_FAILED. The system
  does not falsely claim compensation succeeded. No automatic retries are made.

## Step 3: Kafka event stream

Order, Inventory and Payment now publish domain events while keeping their
existing HTTP behavior. Event Observer is a fifth Java application; it logs
received events and performs no incident detection. User Service does not publish
events in this step. See the [event contract](../docs/events.md) for the JSON
schema, nine event types, payloads, keying, delivery limits and consumer behavior.

### Start and stop Kafka

Install Docker Desktop with Linux containers and its WSL 2 backend enabled on
Windows. Docker Desktop must be running, with hardware virtualization/WSL
available. Allocate enough memory for Kafka alongside five local JVMs (4 GB to
Docker is a reasonable development starting point). Linux users can use Docker
Engine with the Compose plugin.

From the repository root:

```powershell
cd simulated-services
docker compose up -d
docker compose ps -a
docker compose logs kafka-init
```

Expected: kafka is healthy; kafka-init exits successfully (exit code 0).
The initializer creates incident-events with 3 partitions and replication factor 1.
The pinned official apache/kafka:4.2.0 image uses KRaft; ZooKeeper is not used.
Kafka and optional Prometheus are containerized. Java services continue to run locally.

Host clients connect to localhost:9092; Docker-internal tools connect to
kafka:19092. The controller port 29093 is internal. Only 9092 is published,
bound to 127.0.0.1. This plaintext setup is for local development only.

Stop the broker and remove its containers/network:

```powershell
docker compose down
```

The named kafka-data volume remains, including retained events and consumer
offsets. This does not stop separately launched Java applications; use Ctrl+C
in their terminals. Keep default broker port 9092 available.

### Start Event Observer

Build the four simulators with the commands above. From the repository root,
build and start the observer in an additional terminal:

```powershell
mvn.cmd -f simulated-services/event-observer/pom.xml package
mvn.cmd -f simulated-services/event-observer/pom.xml spring-boot:run
```

The observer's health endpoint is http://127.0.0.1:8086/actuator/health.
Use the existing example order workflow, then inspect observer JSON logs for
EVENT_RECEIVED with the same X-Correlation-ID and the order/reservation/payment IDs.

New variables:

| Variable | Applies to | Default |
| --- | --- | --- |
| KAFKA_BOOTSTRAP_SERVERS | Order, Inventory, Payment, Observer | localhost:9092 |
| KAFKA_EVENT_TOPIC | Same | incident-events |
| EVENTS_ENABLED | Order, Inventory, Payment | true |
| KAFKA_CONSUMER_GROUP | Observer | event-observer-v1 |
| SERVER_PORT | Observer | 8086 |

Applications start even if Kafka is down. Producer failures are logged as
EVENT_PUBLISH_FAILED; they do not change business HTTP results. Set
EVENTS_ENABLED=false to explicitly disable sending while doing HTTP-only work.
There is no durable event outbox, exactly-once workflow, or replay of failed sends.
Kafka client retries are bounded by the configured delivery deadline.

### Verify real Kafka delivery

Build all five Java projects, start Kafka, and stop manually running Java services
before running from the repository root:

```powershell
python simulated-services/scripts/verify_step3.py
```

This script starts all five applications, submits success/payment-failure/
inventory-failure workflows, independently reads records using Kafka's console
consumer, and compares those event IDs against the actual observer's receipts.
It checks the generated-correlation-ID case too. It does not pass when Kafka or
the observer was skipped. No Python Kafka package or Testcontainers is required.

For an additional outage check against this local development broker:

```powershell
python simulated-services/scripts/verify_step3.py --check-outage
```

That flag temporarily stops this Compose broker, starts fresh HTTP services with
Kafka unavailable, checks logged send failures and continued business success,
then restores the broker. Do not use it against a broker needed by other work.
The script stops all Java processes it starts, even on failure, but leaves the
broker running; finish with `docker compose down` in simulated-services/.
Use `--base-port 9082` if ports 8082-8086 are occupied (Kafka stays on 9092).

The existing Step 2 script remains available and can run with Kafka stopped.
Its existing HTTP checks still apply. See [Step 3 results](../docs/step-3-verification.md).

## Step 4: monitoring and data collection

The four simulators expose Prometheus-format metrics at /actuator/prometheus:
HTTP counts/status/latency, JVM/process metrics, and bounded business
counters/timers. IDs remain in logs/events rather than metric labels.
Monitoring does not change the HTTP or Kafka workflow.

Follow [the monitoring guide](../docs/monitoring.md) for all startup commands,
host-to-container networking, metric semantics, PromQL examples and shutdown.
Use the monitoring Compose profile and bind simulator JVMs to 0.0.0.0 for Docker
scrapes. Prometheus is optional and is available at http://127.0.0.1:9090.

After building all five JVM projects and starting Kafka/Prometheus, with no
manually running services:

```powershell
python simulated-services/scripts/verify_step4.py
```

See [Step 4 results](../docs/step-4-verification.md). Stop monitoring infrastructure
with docker compose --profile monitoring down in this directory.
