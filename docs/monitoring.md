# Monitoring and data collection - Step 4

Monitoring here means collecting evidence about service behavior: request rates,
latencies, outcomes, JVM/process usage, and whether metrics can be scraped.
This guide covers collection. Step 5 now detects incidents, and Steps 6-8
provide ML, AI investigations and a dashboard. Grafana, centralized logs and
automatic remediation are not implemented.

## Three complementary sources

1. **Metrics:** Micrometer aggregates counters and timers inside each JVM.
   Actuator exposes them as Prometheus text. Prometheus periodically pulls and
   stores samples for later queries.
2. **Structured logs:** individual service JSON records describe requests,
   entities, errors and durations, with correlation IDs.
3. **Kafka domain events:** the Step 3 event contract records business actions,
   preserving correlation IDs across the existing HTTP order workflow.

Metrics summarize behavior and do not identify individual requests. The
Step 5 detector queries Prometheus for aggregate signals and consumes Kafka
events for request evidence. Logs are available for manual inspection; the
detector does not ingest arbitrary log files.

## Architecture

```mermaid
flowchart TD
    Client -->|HTTP| Order["Order :8083"]
    Client -->|HTTP| User["User :8082"]
    Order -->|HTTP| Inventory["Inventory :8085"]
    Order -->|HTTP| Payment["Payment :8084"]
    Order -->|JSON events| Kafka["Kafka :9092"]
    Inventory -->|JSON events| Kafka
    Payment -->|JSON events| Kafka
    Kafka --> Observer["Event Observer :8086"]
    Prom["Prometheus :9090 (optional)"] -->|scrape /actuator/prometheus| User
    Prom -->|scrape /actuator/prometheus| Order
    Prom -->|scrape /actuator/prometheus| Inventory
    Prom -->|scrape /actuator/prometheus| Payment
```

Only the four simulators expose the new metrics endpoint. The foundation backend,
FastAPI service, React frontend and Event Observer are not new scrape targets.
No business service calls Prometheus; it is optional and cannot gate startup.

## Endpoints and standard metrics

| Service | Port | Endpoints |
| --- | ---: | --- |
| User | 8082 | /actuator/health, /actuator/prometheus |
| Order | 8083 | /actuator/health, /actuator/prometheus |
| Payment | 8084 | /actuator/health, /actuator/prometheus |
| Inventory | 8085 | /actuator/health, /actuator/prometheus |
| Prometheus | 9090 | /targets, /query, /api/v1/query, /-/ready |

The four services retain only health and prometheus in their Actuator exposure
list. /actuator/env and /actuator/metrics are not exposed.

Actuator already existed. Step 4 adds the Boot-managed
micrometer-registry-prometheus dependency without changing Spring Boot 3.5.16.

Standard exposed families include:

- http_server_requests_seconds_count: completed HTTP requests, tagged by method,
  route template (uri), status, outcome, exception and service.
- http_server_requests_seconds_sum and _max: HTTP duration in seconds.
- http_server_requests_seconds_bucket: cumulative latency buckets at
  0.1, 0.3, 1 and 3 seconds, plus +Inf.
- jvm_memory_used_bytes, jvm_threads_live_threads and JVM GC metrics.
- process_uptime_seconds, process_start_time_seconds, process_cpu_usage and
  system_cpu_usage where the JVM/platform provides them.

HTTP error counts are derived from the standard request count's status label:
4xx for client/business rejections and 5xx for server/downstream errors. There is
no duplicate custom HTTP-error counter.

GET /actuator/health reports process health. Prometheus's own
`up{job="simulated-services",service="..."}` is 1 after a successful scrape,
0 after a failed scrape. **Neither proves downstream dependencies or business
readiness.** An absent series may mean an unconfigured or not-yet-scraped target.

## Custom metrics

Java names use Micrometer dot notation; the table lists their exported Prometheus
names. All have a fixed service label. Counters are cumulative since JVM start.

| Service | Prometheus name | Semantics / extra labels |
| --- | --- | --- |
| User | simulation_users_requests_total | /api/users requests, including invalid bodies; method GET, POST or OTHER |
| User | simulation_users_creations_total | Successfully stored users only |
| Order | simulation_orders_creations_total | Valid orders entering the workflow, including those later rejected |
| Order | simulation_orders_outcomes_total | outcome: completed, rejected, review_required, error |
| Order | simulation_orders_processing_seconds_* | Timer per outcome; includes downstream calls and compensation |
| Order | simulation_orders_downstream_failures_total | operation: RESERVE_INVENTORY, RELEASE_INVENTORY, PROCESS_PAYMENT; reason: REJECTED, TIMEOUT, UNAVAILABLE |
| Payment | simulation_payments_attempts_total | Valid payment attempts |
| Payment | simulation_payments_outcomes_total | outcome: succeeded, failed, interrupted, error |
| Payment | simulation_payments_processing_seconds_* | Timer per outcome, including artificial delay |
| Inventory | simulation_inventory_reservation_attempts_total | Valid reservation operations, including idempotent replays and business failures |
| Inventory | simulation_inventory_reservation_successes_total | New stock reservations only |
| Inventory | simulation_inventory_reservation_reuses_total | Successful replay of an existing active reservation |
| Inventory | simulation_inventory_reservation_failures_total | reason: INSUFFICIENT_INVENTORY, PRODUCT_NOT_FOUND, RESERVATION_CONFLICT, OTHER |
| Inventory | simulation_inventory_releases_total | Actual stock restoration, including rollback; duplicate releases do not increment |

The timer suffixes are count, sum, max and bucket. Business timers use the same
compact 0.1/0.3/1/3-second buckets as HTTP timers. We do not enable the much larger
automatic percentile histogram bucket set.

Validation failures count as HTTP requests/errors but do not enter order,
inventory or payment business-attempt counters. User requests count at the HTTP
filter boundary, so invalid User requests are included.

A payment timeout may later succeed. The Order outcome is review_required; the
Payment result eventually becomes succeeded rather than falsely recording a
failed payment. Interrupted processing has its own outcome. Unexpected failures
are recorded as error, with a completed timer in a finally block.

Inventory releases include manual releases as well as workflow compensation.
There is no separate rollback-only counter because that distinction is not part
of the current reservation contract.

We use **creations**, not **created**, in counter names because the Prometheus
client reserves the _created suffix. Endpoint tests assert the exported names.

## Labels and logs

No correlationId, orderId, paymentId, reservationId, userId or productId is used
as a metric label. These would create a growing number of time series.
All custom label values come from fixed internal outcomes, operations and reasons.
Spring's HTTP metrics use route templates, not per-entity URL paths.

All four services retain their JSON logging and now include serviceName alongside
the existing service field. Request/business logs include:

- @timestamp, level, message and operation
- service and serviceName
- correlationId, matching the response X-Correlation-ID
- relevant entity IDs
- status/errorCode and exception details when applicable
- durationMs for requests, orders, payments and downstream calls

Startup/framework logs have no request context and may omit correlation/operation.
IDs remain in logs and Kafka events; no tracing or log collection platform is added.
Existing event serialization and X-Correlation-ID behavior are unchanged.

## Manual setup

Requirements: JDK 21, Maven 3.9+, Docker Desktop with Linux containers (WSL 2 on
Windows), and Python 3.12+ for verification. Start Docker Desktop first.

From the repository root, build all five JVM applications:

```powershell
foreach ($project in @("user-service", "inventory-service", "payment-service", "order-service", "event-observer")) {
    mvn.cmd -B -ntp -f "simulated-services/$project/pom.xml" package
    if ($LASTEXITCODE -ne 0) { throw "Build failed: $project" }
}
```

Start Kafka and optional Prometheus:

```powershell
cd simulated-services
docker compose --profile monitoring up -d
docker compose --profile monitoring ps -a
docker compose --profile monitoring exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
cd ..
```

To run **only Prometheus**, without starting Kafka:

```powershell
docker compose -f simulated-services/docker-compose.yml --profile monitoring up -d prometheus
```

Ordinary `docker compose up -d` starts the existing Kafka services only.
Prometheus has no dependency on Kafka in Compose.

### Host networking for scrapes

The Java services still run on the host. Prometheus uses
host.docker.internal:8082 through :8085, not Docker service names for JVMs that
are not containerized. Compose supplies a host-gateway alias for Linux too.

For container-to-host access, set SERVER_ADDRESS=0.0.0.0 in each simulator's
terminal. This binds the API/Actuator port on host interfaces. Normal development
still defaults to 127.0.0.1; restore that value or remove the variable when you
do not need Docker scrapes. Prometheus's own UI remains bound to host loopback.

Open four terminals **at the repository root**, one command block per terminal:

```powershell
# Terminal 1
$env:SERVER_ADDRESS = "0.0.0.0"
mvn.cmd -f simulated-services/user-service/pom.xml spring-boot:run
```

```powershell
# Terminal 2
$env:SERVER_ADDRESS = "0.0.0.0"
mvn.cmd -f simulated-services/inventory-service/pom.xml spring-boot:run
```

```powershell
# Terminal 3
$env:SERVER_ADDRESS = "0.0.0.0"
mvn.cmd -f simulated-services/payment-service/pom.xml spring-boot:run
```

```powershell
# Terminal 4
$env:SERVER_ADDRESS = "0.0.0.0"
mvn.cmd -f simulated-services/order-service/pom.xml spring-boot:run
```

For Kafka receipt logs, use a fifth terminal:

```powershell
mvn.cmd -f simulated-services/event-observer/pom.xml spring-boot:run
```

On macOS/Linux use `mvn` and `export SERVER_ADDRESS=0.0.0.0`.
If Windows Firewall blocks container-to-host Java traffic, permit the local
development traffic before testing scrapes. A down target's last error is visible
at http://127.0.0.1:9090/targets.

Existing SERVER_PORT, downstream URL and failure-simulation variables remain
supported. If ports change, update monitoring/prometheus.yml to match and restart
Prometheus. The default scrape configuration and Step 4 script use 8082-8085.

## View metrics and generate evidence

Retrieve a scrape directly:

```powershell
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8083/actuator/prometheus).Content
```

Open http://127.0.0.1:9090/targets to see all four targets.
Use the Prometheus query UI or HTTP API to query stored samples.

From the repository root, create normal traffic:

```powershell
$headers = @{ "X-Correlation-ID" = "monitoring-demo-001" }
$user = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8082/api/users -Headers $headers -ContentType application/json -Body '{"name":"Telemetry","email":"telemetry@example.test"}'
$body = @{ userId = $user.id; productId = "SKU-001"; quantity = 2; amount = 25.00 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8083/api/orders -Headers $headers -ContentType application/json -Body $body
```

To create a controlled failure, stop Payment with Ctrl+C, set
`$env:SIMULATED_FORCE_FAILURE = "true"` in its terminal, and run it again.
Submit another order: expect 422, payment failure and release counters to rise.
Reset the variable to false and restart to restore success.
Use SIMULATED_LATENCY_MS=2000 to observe latency; make it exceed Order's configured
DOWNSTREAM_READ_TIMEOUT_MS to reproduce a timeout. See the existing
[simulator guide](../simulated-services/README.md) for all fault settings.

Useful PromQL (these are queries, **not alert/detection rules**):

```promql
up{job="simulated-services"}
sum by (service) (rate(http_server_requests_seconds_count{uri!~"/actuator/.*"}[5m]))
sum by (service) (rate(http_server_requests_seconds_count{status=~"5.."}[5m]))
simulation_orders_outcomes_total{outcome="rejected"}
simulation_payments_outcomes_total{outcome="failed"}
simulation_inventory_reservation_failures_total
sum by (service) (rate(simulation_payments_processing_seconds_sum[5m]))
  / sum by (service) (rate(simulation_payments_processing_seconds_count[5m]))
```

Rates require multiple samples and a nonzero request rate for a meaningful average.
A missing downstream-failure series means that combination has not happened yet.
Counters reset when a JVM restarts; use rate/increase over suitable windows rather
than assuming raw totals survive restarts.

## Verification and shutdown

Stop manually running Java applications, leave Kafka/Prometheus running, then:

```powershell
python simulated-services/scripts/verify_step4.py
python simulated-services/scripts/verify_step3.py --check-outage
```

The Step 4 script requires real Prometheus and Kafka; it does not silently skip
them. It checks fresh target scrape timestamps before comparing PromQL samples
against known request counts, and validates real Event Observer receipts.
It tests successes, business failures, repeated releases, artificial latency and
payment timeouts. It stops its five Java processes on success or failure.

To verify optional infrastructure and run the old HTTP regression:

```powershell
docker compose -f simulated-services/docker-compose.yml --profile monitoring down
python simulated-services/scripts/verify_step2.py
```

Stop manually launched Java processes with Ctrl+C. Compose down does not stop
host JVMs. Named Kafka/Prometheus volumes remain on disk. Prometheus retention is
one day and 256 MB of TSDB blocks; this is not an overall process/disk quota.

## Limits and future use

Prometheus scrapes every 5 seconds with a 3-second timeout. Very short JVM runs or
restarts between scrapes can lose unsampled data. JVM counters and business stores
reset independently; Prometheus retains past samples in its local volume.
There is no durable analytics store or telemetry API in the main backend.

Step 5 can query the Prometheus HTTP API for these aggregate metrics and use the
existing Kafka event contract for request-level evidence. No detector, threshold
evaluation, alert rules or evidence correlation engine is implemented in Step 4.

See [verification results](step-4-verification.md) for actual test/run results.

References:
[Spring Boot metrics](https://docs.spring.io/spring-boot/3.5/reference/actuator/metrics.html),
[Micrometer naming](https://docs.micrometer.io/micrometer/reference/concepts/naming.html),
[Prometheus installation](https://prometheus.io/docs/prometheus/latest/installation/),
[Docker host networking](https://docs.docker.com/desktop/features/networking/networking-how-tos/).

The Step 10 suite checks both scrape jobs and measured incident evidence. A payment decline (HTTP 422) does not count toward the HTTP 5xx rule; downstream timeouts (HTTP 504) do. See [final verification](step-10-verification.md).
