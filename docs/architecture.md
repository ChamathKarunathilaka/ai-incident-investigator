# Architecture decisions - Steps 1 through 6

## Existing project boundaries

The monorepo contains independently built backend, frontend, Python AI-service
foundation, four commerce simulators, and an Event Observer. There is no shared library, parent
aggregator, database or root build orchestrator.

The investigation backend still exposes only /api/health. React renders its
foundation page, and FastAPI exposes /health. These components do not call the
simulators yet.

## Implemented Step 2 topology

```mermaid
flowchart TD
    User["User Service :8082"]
    Order["Order Service :8083"]
    Order -->|"HTTP reserve / release + X-Correlation-ID"| Inventory["Inventory Service :8085"]
    Order -->|"HTTP payments + X-Correlation-ID"| Payment["Payment Service :8084"]
    Order -.->|"Future only: user existence check"| User
```

Only solid arrows are implemented. User Service is standalone in this step;
Order stores a syntactically valid user UUID without fetching it.
USER_SERVICE_URL is omitted until it is needed.

## Simulator design

- Each simulator has its own Spring Boot 3.5.16 Maven project and package.
  Small local web helpers are duplicated intentionally to preserve independence.
- Controllers validate typed request records. Store/workflow classes own state and
  business operations. Immutable response records avoid accidental shared mutation.
- ConcurrentHashMap stores users, payments and completed/rejected order outcomes.
  Inventory synchronizes the stock check and update with its reservation ledger
  to prevent overselling and repeated-release stock inflation.
- Order uses Spring RestClient with bounded connect/read timeouts. It reserves
  stock, processes payment, and compensates stock on definite payment rejection.
- A payment timeout or transport/server error does not prove payment failure.
  Such orders remain REVIEW_REQUIRED, even if inventory compensation succeeds.
  Uncertain inventory reservation or failed compensation also requires manual review.
- No distributed transaction, business-operation retry, durable business state, automatic reconciliation, or
  production payment guarantee is claimed.
- Payment fault settings apply only to valid payment POSTs. A deterministic
  fractional accumulator implements failure rate; an injectable sleeper keeps
  automated latency tests fast. Live verification checks actual wall-clock delay.
- A request filter puts a bounded correlation ID in MDC and the response header,
  then clears it when the request ends. RestClient propagates it downstream.
- Built-in JSON logging includes request context, business operations and timing.
  The four simulators expose Actuator health and Prometheus metrics. Optional
  Prometheus stores samples; there is no centralized log collection.
- All services bind to loopback by default. URLs, ports, timeout and payment fault
  settings are configuration-driven. No secrets are needed.

## Future architecture

Java owns the public incident/evidence API and will own investigation
orchestration. Python owns ML inference (Step 6) and will own LLM reports
(Step 7); Java calling Python over HTTP/JSON for either is not implemented
yet - Step 6's prediction endpoint is currently called directly (by an
operator, a script, or eventually the investigation module), not
automatically from `IncidentDetectionEngine`. React will call the Java
investigation backend. Simulators emit events through Kafka to Event
Observer and to the backend's incident detector. PostgreSQL, an LLM,
broader Docker deployment and CI/CD remain unimplemented.

The incident and investigation modules will initially be feature packages in one
backend application, not separate deployables. API/event contracts and integrations
will be designed in their respective steps.

The current specifications take precedence over the original draft roadmap:
simulators are Step 2, Kafka is Step 3, monitoring is Step 4, incident
detection is Step 5, ML root-cause prediction is Step 6, and persistence
remains deferred. See the root README's revised ten-step plan and
[simulator guide](../simulated-services/README.md).

## Step 3 event infrastructure

Kafka provides one shared log of domain actions for future investigation work.
Order, Inventory and Payment publish JSON after relevant actions; User remains
standalone. Event Observer consumes and logs these events. The investigator
backend and Python service are not connected to Kafka yet.

```mermaid
flowchart TD
    Client --> Order["Order Service"]
    Order -->|HTTP reserve / release| Inventory["Inventory Service"]
    Order -->|HTTP payment| Payment["Payment Service"]
    Order -->|JSON events| Kafka["KRaft Kafka / incident-events"]
    Inventory -->|JSON events| Kafka
    Payment -->|JSON events| Kafka
    Kafka --> Observer["Event Observer"]
    Kafka -.-> Future["Future incident detection / AI"]
```

The broker runs in Docker Compose, while all Java applications run on the host.
incident-events has three partitions and replication factor one for the single
local broker. Correlation ID is the Kafka record key as well as an envelope field.

A bounded publisher executor prevents Kafka metadata/buffer waits from blocking
HTTP requests. Acknowledged sends and failed sends have different explicit logs.
No durable outbox or cross-service transaction is claimed. The same correlation
key chooses the same partition, but separate asynchronous producers do not impose
a global arrival order across services.

The observer uses a typed JSON envelope, validates metadata and logs the receipt.
It commits progress after processing; redelivery is possible. Malformed records
are logged and skipped. It does not detect incidents or run AI.

Spring Kafka versions come from the existing Spring Boot dependency management.
Small event DTO/publisher code is local to each producer, avoiding a shared
build dependency; the JSON contract is documented centrally in
[events.md](events.md). [Verification results](step-3-verification.md) distinguish
unit tests, real broker delivery and the existing HTTP regression checks.

## Step 4 telemetry

Prometheus runs in the optional Compose monitoring profile on loopback port 9090.
It pulls /actuator/prometheus from the four host JVMs using
host.docker.internal:8082-8085 every five seconds. Set SERVER_ADDRESS=0.0.0.0
for these local monitoring runs; normal service defaults remain loopback.
No service calls Prometheus or requires it to start.

Boot-managed Micrometer provides HTTP, JVM and process metrics. Small per-service
metric helpers record business attempts, outcomes, durations, downstream failures
and inventory compensation. HTTP errors use the existing status label. Health
and Prometheus up describe process/scrape availability, not business readiness.

Metric labels use fixed service names, outcomes, operations and reasons.
Correlation/entity IDs stay in JSON logs and Kafka events, avoiding unbounded
time series. Logs retain service and add serviceName. The synchronous workflow,
event schema and correlation propagation are unchanged.

No additional telemetry DTO is needed: Prometheus samples and the existing
versioned event envelope already represent the collected data.

See [monitoring.md](monitoring.md) for the diagram, exact metric contract,
manual startup, PromQL examples and limitations.

## Step 5 incident detection

The foundation backend (`backend/`) now owns a deterministic incident
detection engine, one Spring Boot application reusing the Step 4 telemetry
without adding a second monitoring system. It polls Prometheus with its own
`RestClient` for scrape availability, HTTP request/error/duration counters and
downstream-failure counters, and it runs a real `@KafkaListener` on the same
`incident-events` topic Steps 3 producers already write, watching for
`PaymentFailed`, `InventoryReservationFailed`, `OrderRejected` and
`OrderReviewRequired`. A single `@Scheduled` evaluation loop (default every
5 seconds) turns both telemetry streams into `Incident` records through
threshold rules, all of which are externalized as validated
`@ConfigurationProperties` rather than hardcoded.

```mermaid
flowchart TD
    Kafka["Kafka incident-events"] --> Window["BusinessEventWindow (rolling)"]
    Prom["Prometheus :9090"] --> Telemetry["PrometheusTelemetry"]
    Window --> Rules["DetectionRules"]
    Telemetry --> Rules
    Rules --> Engine["IncidentDetectionEngine"]
    Engine --> Store["InMemoryIncidentStore"]
    Engine -->|IncidentDetected / IncidentResolved| Kafka
    Store --> API["/api/incidents (Spring MVC)"]
```

Deduplication keys each decision by (incident type, affected service,
downstream service): a condition that keeps breaching its threshold updates
the same open incident instead of creating duplicates every evaluation cycle;
crossing back under threshold resolves it and frees the key for a future,
distinctly-identified recurrence. The store is an in-memory
`IncidentStore` interface implementation, so a persistent store can replace it
later without touching the engine, controller or their tests. Incidents do
not survive a backend restart in this step.

Detected/resolved incidents are published back onto the existing
`incident-events` topic (no second topic) using the unchanged schema-version-1
envelope, with `serviceName=incident-detector`; the listener explicitly
ignores events from that service name to avoid a feedback loop. Publication
reuses the same bounded single-worker executor pattern the three simulators
use for their own Kafka sends.

Full rule thresholds, the incident domain model, the API surface, the
deduplication state machine and known limitations are documented in
[incident-detection.md](incident-detection.md); verification results are
recorded there and reproducible with `simulated-services/scripts/verify_step5.py`.

## Step 6 ML root-cause prediction

Step 6 lives entirely in `ai-service/` (Python) and is a separate, optional
capability behind a clean HTTP boundary - it does not modify the backend, the
incident detector, Kafka or Prometheus. A caller supplies the same kind of
telemetry evidence the backend already collects (Prometheus request/error/
latency/availability signals and Kafka-derived business failure counts) to
`POST /api/ml/root-cause/predict`, and gets back the four simulated services
ranked by a trained classifier's own probabilities.

```mermaid
flowchart TD
    Gen["ai-service/scripts/generate_dataset.py"] -->|real Prometheus + Kafka telemetry from controlled scenarios| CSV["data/root_cause_dataset.csv"]
    CSV --> Train["ai-service/scripts/train_model.py"]
    Train -->|joblib artifact| Model["models/root_cause_model.joblib"]
    Model --> API["POST /api/ml/root-cause/predict"]
```

The training data is not invented: `generate_dataset.py` boots the real four
simulators against real Kafka/Prometheus, drives the same controlled-failure
mechanisms Steps 2 and 5 already use (payment force-failure/latency,
inventory exhaustion, stopping a service), and labels each captured
telemetry snapshot with the actually-injected root cause. The classifier is
a scikit-learn `RandomForestClassifier` inside a `ColumnTransformer` pipeline
(one-hot categorical + passthrough numeric features), trained with a fixed
random seed and evaluated on a held-out stratified split before the final
artifact is saved - see [ml-root-cause.md](ml-root-cause.md) for the feature
schema, exact metrics, live verification results and limitations
(particularly: this is a small, cleanly-separable baseline dataset, not a
production-grade claim).

The backend's `IncidentDetectionEngine` is deliberately **not** wired to call
this endpoint automatically in this step, to avoid coupling Step 5's working
detector to a large architectural change; that integration is left as future
work. `simulated-services/scripts/verify_step6.py` verifies the live
prediction API end to end and then re-runs `verify_step5.py` (which chains
Steps 4/3/2) to confirm nothing already working regressed.
