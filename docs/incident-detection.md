# Incident detection - Step 5

Step 4 collects telemetry (metrics, structured logs, Kafka domain events).
Step 5 turns that telemetry into **incidents** using deterministic, rule-based
detection. Step 6 predicts probable root cause with ML, consuming the incidents this
step produces through the Python evidence collector. ML, AI investigations and
the dashboard are separate implemented components; automatic remediation is absent.

```text
Step 4  ->  collect telemetry (metrics, logs, Kafka events)
Step 5  ->  detect incidents (this step: deterministic rules, in-memory store, API)
Step 6  ->  predict root cause with ML (implemented)
```

## Pipeline

```mermaid
flowchart TD
    Prom["Prometheus :9090"] -->|PromQL over the backend's own HTTP client| Telemetry["PrometheusTelemetry"]
    Kafka["Kafka incident-events"] -->|@KafkaListener, batch| Window["BusinessEventWindow"]
    Telemetry --> Rules["DetectionRules"]
    Window --> Rules
    Rules --> Engine["IncidentDetectionEngine (scheduled)"]
    Engine --> Store["IncidentStore (in-memory)"]
    Engine --> Publisher["IncidentLifecyclePublisher"]
    Publisher -->|IncidentDetected / IncidentResolved| Kafka
    Store --> API["/api/incidents"]
```

The detection engine lives inside the existing Spring Boot backend
(`backend/`, project port 8081; Spring fallback 8080 if unset) as a new `com.aiincidentinvestigator.incidents`
package. It does not introduce a second monitoring system: it reads the same
Prometheus instance and the same `incident-events` Kafka topic that Steps 3
and 4 already produce, and it does not replace the synchronous HTTP order
workflow.

## Telemetry sources

- **Prometheus (`PrometheusTelemetry`)** — queries `up`, request count, 5xx
  count, summed request duration, and downstream-failure counters over a
  rolling `window-seconds` for the four simulators (`user-service`,
  `order-service`, `payment-service`, `inventory-service`). A scrape is
  treated as stale (and telemetry as "unknown", not "down") once its age
  exceeds `telemetry-freshness-ms`. Actuator's own `/actuator.*` requests are
  excluded from the HTTP metrics so the detector never reacts to its own
  scraping.
- **Kafka (`BusinessEventListener` + `BusinessEventWindow`)** — a real
  `@KafkaListener` on `incident-events` (same topic, same envelope, group
  `incident-detector-v1` by default) feeds a rolling in-memory window of
  `PaymentFailed`, `InventoryReservationFailed`, `OrderRejected` and
  `OrderReviewRequired` events. The engine's own `IncidentDetected` /
  `IncidentResolved` events are explicitly excluded from the window so the
  detector cannot trigger on itself.

Recovery for business (Kafka-sourced) incidents additionally requires the
consumer to have confirmed it is caught up to the partition end offset
(`BusinessEventWindow.canResolve`); otherwise an incident could be marked
resolved simply because no new failing events arrived while the consumer was
behind or disconnected.

## Incident model

`Incident` (`backend/src/main/java/.../incidents/Incident.java`) is a record:

| Field | Notes |
| --- | --- |
| incidentId | Random UUID, stable for the life of one open/resolved incident |
| detectedAt / updatedAt / resolvedAt | UTC instants |
| incidentType | `SERVICE_UNAVAILABLE`, `HIGH_ERROR_RATE`, `HIGH_LATENCY`, `PAYMENT_FAILURE`, `INVENTORY_FAILURE`, `ORDER_FAILURE`, `DOWNSTREAM_FAILURE` |
| severity | `MEDIUM`, `HIGH`, `CRITICAL` (see below; `LOW` is not currently produced by any rule) |
| affectedService / downstreamService | downstreamService is only set for `DOWNSTREAM_FAILURE` |
| title / description | Human-readable summary and rule description |
| status | `OPEN`, `RESOLVED` |
| evidence | Ordered list of `Evidence` (timestamp, signal, measured value, threshold, window, details, and the originating Kafka `eventId`/`correlationId` when applicable) |
| correlationId | Present for Kafka-sourced incidents; null for pure metric incidents |
| source | `PROMETHEUS` or `KAFKA` |

`Incident.Key` (type + service + downstream) is the deduplication identity
described below.

Severity is fixed per rule, not computed from the measured value:
`SERVICE_UNAVAILABLE` is `CRITICAL`; `HIGH_ERROR_RATE`, `PAYMENT_FAILURE`,
`INVENTORY_FAILURE`, `ORDER_FAILURE` and `DOWNSTREAM_FAILURE` are `HIGH`;
`HIGH_LATENCY` is `MEDIUM`.

## Detection rules

All thresholds live in `DetectionRules`/`DetectionProperties`, not hardcoded
in business logic.

| Rule | Signal | Condition |
| --- | --- | --- |
| SERVICE_UNAVAILABLE | Prometheus `up` for a service | `up == 0` continuously for `unhealthy-duration-ms`. An unreachable/stale Prometheus scrape (`available == null`) is treated as *unknown*, never as unavailable or as a false recovery. |
| HIGH_ERROR_RATE | 5xx / total HTTP requests over `window-seconds` | ratio `> error-rate-threshold`, only once `minimum-requests` samples exist (avoids reacting to one-off errors on low traffic) |
| HIGH_LATENCY | mean HTTP response duration over `window-seconds` | mean ms `> latency-threshold-ms`, same minimum-requests guard |
| PAYMENT_FAILURE | Kafka `PaymentFailed` events, payment-service | distinct event count in the rolling window `>= payment-failure-threshold` |
| INVENTORY_FAILURE | Kafka `InventoryReservationFailed` events, inventory-service | count `>= inventory-failure-threshold` |
| ORDER_FAILURE | Kafka `OrderRejected` / `OrderReviewRequired` events, order-service | count `>= order-failure-threshold` |
| DOWNSTREAM_FAILURE | Prometheus `simulation_orders_downstream_failures_total`, attributed to `payment-service` or `inventory-service` | increase `>= downstream-failure-threshold`; `downstreamService` on the incident names the specific dependency |

The engine runs all rules every evaluation cycle (`evaluation-interval-ms`,
default 5000 ms) via a single `@Scheduled` method, so unrelated conditions
(e.g. a payment failure and a latency spike) are detected independently and
can be open at the same time.

## Configuration

`backend/src/main/resources/application.properties`, all overridable by
environment variable:

```properties
incident-detection.enabled=${INCIDENT_DETECTION_ENABLED:true}
incident-detection.evaluation-interval-ms=${DETECTION_INTERVAL_MS:5000}
incident-detection.window-seconds=${DETECTION_WINDOW_SECONDS:60}
incident-detection.error-rate-threshold=${ERROR_RATE_THRESHOLD:0.2}
incident-detection.minimum-requests=${MINIMUM_REQUESTS:5}
incident-detection.latency-threshold-ms=${LATENCY_THRESHOLD_MS:1000}
incident-detection.payment-failure-threshold=${PAYMENT_FAILURE_THRESHOLD:3}
incident-detection.inventory-failure-threshold=${INVENTORY_FAILURE_THRESHOLD:3}
incident-detection.order-failure-threshold=${ORDER_FAILURE_THRESHOLD:3}
incident-detection.downstream-failure-threshold=${DOWNSTREAM_FAILURE_THRESHOLD:3}
incident-detection.unhealthy-duration-ms=${UNHEALTHY_DURATION_MS:15000}
incident-detection.telemetry-freshness-ms=${TELEMETRY_FRESHNESS_MS:15000}
incident-detection.prometheus-url=${PROMETHEUS_URL:http://127.0.0.1:9090}
```

`DetectionProperties` is a validated `@ConfigurationProperties` record
(`jakarta.validation` `@Min`/`@Max`/`@DecimalMin`/`@DecimalMax`/`@NotBlank`);
the application fails fast on startup if a value is out of range. Setting
`incident-detection.enabled=false` disables both the scheduled evaluation and
the Kafka listener's `autoStartup`.

## Deduplication and lifecycle

Every decision from a rule carries an `Incident.Key` (type, service,
downstream-or-null). The store keeps at most one **active** incident per key:

```text
Condition first breaches threshold  -> IncidentStore has no active entry for that key
                                     -> new incident created, status OPEN, IncidentDetected published
Condition still breaching           -> active entry for that key found -> same incidentId updated
                                        (evidence/updatedAt refreshed); no new incident, no new event
Condition drops below threshold     -> active entry resolved, status RESOLVED, resolvedAt set,
                                        IncidentResolved published, key freed
Condition breaches again later      -> key is free -> a new incidentId is created
```

This is enforced in `IncidentDetectionEngine.apply` against
`IncidentStore.active(key)`, so the same fault reported dozens of times across
evaluation cycles updates one record instead of creating duplicates, and a
resolved-then-recurring fault correctly gets a fresh identity rather than
resurrecting the old one.

## Storage

`IncidentStore` is an interface; `InMemoryIncidentStore` is the only
implementation (two `synchronized` maps: all incidents by ID, and the
active-key -> ID index for deduplication). **Incidents are lost on backend
restart.** No database is introduced in this step — a persistent
implementation can be added later behind the same interface without changing
`IncidentDetectionEngine`, `IncidentController`, or the tests that exercise
them through the interface.

## API

| Method | Path | Behavior |
| --- | --- | --- |
| GET | /api/incidents | All incidents (open and resolved), oldest first |
| GET | /api/incidents/active | Only `status == OPEN` |
| GET | /api/incidents/{id} | 404 if the UUID is unknown, 400 if it isn't a UUID |
| GET | /api/incidents/{id}/evidence | Just the evidence list for that incident (404/400 as above) |

## Kafka integration

Detected and resolved incidents are published back onto the existing
`incident-events` topic (no second topic) using the same schema-version-1
envelope as Steps 2/3, with `serviceName=incident-detector`,
`entityId=<incidentId>`, and `eventType` of `IncidentDetected` or
`IncidentResolved`. `correlationId` is the triggering business correlation ID
when known (Kafka-sourced incidents), or the incident ID itself for
Prometheus-only incidents (`SERVICE_UNAVAILABLE`, `HIGH_ERROR_RATE`,
`HIGH_LATENCY`, `DOWNSTREAM_FAILURE`), which have no single originating
request. Publication runs on the same bounded single-worker executor pattern
used by the simulators (`KafkaLifecyclePublisher`); a publish failure is
logged but never affects the incident's state in the store, and the listener
that reads `incident-events` explicitly ignores the detector's own
`serviceName=incident-detector` events to prevent feedback loops.

## Limitations

- In-memory only; restarting the backend clears all incident history.
- Deduplication key is coarse (type + service + downstream); two unrelated
  root causes that happen to raise the same rule for the same service are
  reported as one incident.
- Rules are threshold-based, not statistical/adaptive; a threshold tuned for
  the simulator's request volume needs `minimum-requests` and window
  adjustment before it is meaningful at very different traffic levels.
- Prometheus is polled by the backend's own HTTP client, not pushed; detection
  latency includes the Prometheus scrape interval plus `evaluation-interval-ms`.
- No authentication/authorization on the incident API, consistent with the
  rest of this stage of the project.
- No root-cause reasoning: DOWNSTREAM_FAILURE names a dependency but does not
  attempt to distinguish a dependency's own fault from a network/timeout
  issue. That correlation is left to Step 6.

## Manual verification

```powershell
cd simulated-services
docker compose --profile monitoring up -d
cd ..
mvn -q -f backend/pom.xml -DskipTests package
mvn -q -f simulated-services/user-service/pom.xml -DskipTests package
mvn -q -f simulated-services/order-service/pom.xml -DskipTests package
mvn -q -f simulated-services/payment-service/pom.xml -DskipTests package
mvn -q -f simulated-services/inventory-service/pom.xml -DskipTests package
mvn -q -f simulated-services/event-observer/pom.xml -DskipTests package
python simulated-services/scripts/verify_step5.py
```

`verify_step5.py` starts all five simulator/observer jars and the backend
against the real Kafka/Prometheus containers, drives normal traffic (asserts
zero false incidents), then forces payment failure, inventory exhaustion,
user-service unavailability, elevated payment latency and downstream
timeouts in turn — checking incident type/severity/source/correlation,
deduplication across repeated evaluation cycles, resolution on recovery, and
that `IncidentDetected`/`IncidentResolved` reach the real Event Observer. By
default it then runs the Step 4, Step 3 and Step 2 regression scripts and
brings the Compose stack down; pass `--skip-regressions` to run Step 5 alone
and leave the containers running.

Automated unit/integration tests: `backend/src/test/java/.../incidents/`
(`DetectionRulesTest`, `BusinessEventWindowTest`, `IncidentEngineTest`,
`IncidentApiTest`, `KafkaIntegrationTest`, `PrometheusTelemetryTest`,
`ConfigurationValidationTest`) — run with `mvn -f backend/pom.xml test`.

Step 10 additionally verifies recurrence after resolution with a new incident ID and deduplication across three observed `updatedAt` changes. Thresholds remain unchanged. See [final verification](step-10-verification.md).
