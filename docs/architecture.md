# Architecture decisions - Steps 1 through 10

## Existing project boundaries

The monorepo contains independently built backend, frontend, Python AI-service
foundation, four commerce simulators, and an Event Observer. There is no shared library, parent
aggregator, database or root build orchestrator.

The backend exposes incident and evidence APIs and detects faults from
Prometheus and Kafka. React calls the backend and Python service directly.
Python gathers incident evidence and live metrics for ML and AI investigations.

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
orchestration. Python owns ML inference (Step 6) and the LLM investigation
agent (Step 7); Java calling Python over HTTP/JSON for either is not
implemented yet - both the Step 6 prediction endpoint and the Step 7
investigation endpoint are currently called directly (by an operator, a
script, or eventually a future investigation module), not automatically
from `IncidentDetectionEngine`. React currently calls Java incident APIs and
Python investigation APIs directly. Order, Payment and Inventory emit Kafka
events consumed by Event Observer and the incident detector. PostgreSQL and
Java-mediated investigation remain future ideas; Docker Compose and CI exist.

The incident and investigation modules will initially be feature packages in one
backend application, not separate deployables. API/event contracts and integrations
will be designed in their respective steps.

The current specifications take precedence over the original draft roadmap:
simulators are Step 2, Kafka is Step 3, monitoring is Step 4, incident
detection is Step 5, ML root-cause prediction is Step 6, the AI investigation
agent is Step 7, and persistence remains deferred. See the root README's
revised ten-step plan and [simulator guide](../simulated-services/README.md).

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

## Step 7 AI investigation agent

Step 7 also lives entirely in `ai-service/` (Python, `app/investigation/`)
and is likewise a separate, independently callable HTTP capability - not
wired into the backend automatically, for the same reason Step 6 wasn't.
Given a Step 5 `incident_id`, `POST /api/investigations` gathers evidence
through a small controlled tool layer (`get_incident`/`get_incident_evidence`
over HTTP to the backend's existing read-only incident API,
`get_service_metrics` via the same PromQL `PrometheusTelemetry.java` uses,
`get_root_cause_prediction` calling the Step 6 classifier in-process, and a
recorded events from the incident and correlation-matched backend evidence
(Step 10), since `ai-service` has no live Kafka consumer), builds a prompt
that clearly separates instructions from evidence, and asks an
`LLMProvider` for a structured, schema-validated investigation.

`InvestigationService` depends only on the `LLMProvider` abstraction
(`OpenAIProvider` for a real OpenAI-compatible call over `httpx`,
`FakeLLMProvider` for deterministic tests, `NullProvider` when no
`LLM_API_KEY` is configured), never a vendor SDK directly. Every LLM
response is validated against a strict Pydantic schema before it is
trusted; anything that fails validation - including a model that was
tricked by injected instruction-like text inside the evidence into replying
with free text instead of the schema - falls back to a deterministic,
evidence-only investigation (`app/investigation/fallback.py`) rather than
being returned to the caller. This validation step, not prompt wording
alone, is what actually prevents a successful prompt injection from
reaching a client as if it were a real finding.

Step 7 does not replace Step 5's detector or Step 6's classifier, does not
persist to a database (an in-memory store, same trade-off as Step 5's
`InMemoryIncidentStore`), and does not require a paid LLM key to run - see
[ai-investigation.md](ai-investigation.md) for the full evidence flow,
prompt design, failure handling and live verification results.

## Step 8 React incident dashboard

Step 8 is `frontend/` (React 19 + TypeScript + Vite), the first client of
the Steps 5-7 APIs from a browser. It calls the real backend
(`/api/incidents`, `/api/incidents/{id}`, `/api/incidents/{id}/evidence`)
and the real AI service (`/api/ml/root-cause/predict`-family,
`/api/investigations`) directly - there is no server-side proxy and no mock
data in the running application.

One small, additive AI-service endpoint was added for this step:
`GET /api/ml/root-cause/for-incident/{incident_id}` (`app/api/ml_root_cause.py`).
It reuses Step 7's `EvidenceCollector` (refactored into a shared
`get_evidence_collector()` singleton, alongside `get_investigation_service()`)
to gather the same real Prometheus/Kafka-derived features Step 7 uses, then
returns just the Step 6 prediction - skipping the LLM/prompt layer entirely.
This lets the dashboard's "Root Cause Analysis" section show an accurate,
telemetry-backed prediction immediately when an incident is selected,
without forcing the user to wait for (or pay for) a full AI investigation
first. It does not replace `POST /api/ml/root-cause/predict` (which still
takes caller-supplied features) or `POST /api/investigations`.

**CORS** is the only other backend-adjacent change: both the Java backend
(`backend/src/main/java/.../web/WebConfig.java`, a `WebMvcConfigurer`
scoped to `/api/**`, GET/POST only) and the AI service
(`ai-service/app/main.py`, Starlette's `CORSMiddleware`) grant access to an
explicit origin allowlist (`http://127.0.0.1:5173` /
`http://localhost:5173` by default, `app.cors.allowed-origins` /
`CORS_ALLOWED_ORIGINS` to override) - never a wildcard. A request from any
other origin is rejected outright (Spring returns 403 for a disallowed
cross-origin request; this is stricter than the minimum bar of "just don't
grant the CORS header"). Prometheus's own `--web.cors.origin` flag
(`simulated-services/docker-compose.yml`) was set the same way, solely so
the dashboard's System Status panel can check it directly - no other
Prometheus behavior changed.

The frontend's own architecture (API layer, typed models mirroring the real
backend JSON, hooks, components) is documented in
[../frontend/README.md](../frontend/README.md), since it is entirely
self-contained within `frontend/`. No router was added (one list/detail
page), no state-management library was added (React's built-in state is
sufficient at this size), and no authentication was added (out of scope for
this stage, same as every other API in this project).

`simulated-services/scripts/verify_step8.py` starts the full stack
(simulators, Event Observer, backend, ai-service, and the Vite dev server),
injects a real controlled incident, and checks the dashboard's exact API
surface end-to-end including the CORS grant/rejection behavior above, before
re-running `verify_step7.py` (which chains to Steps 6/5/4/3/2).

## Step 9 Docker + CI/CD

Step 9 containerizes the eight applications Steps 1-8 already run as host
processes and adds a GitHub Actions pipeline. It does not change what any
of them do - same jars, same FastAPI app, same React build - only how
they're packaged and how they reach each other.

`simulated-services/docker-compose.yml` gained a new **`full-stack`
profile** containing all eight application services, alongside the
existing `kafka` service (no profile - always on) and `prometheus`
(`monitoring` profile, now also `full-stack`). This is additive: `docker
compose up -d` and `docker compose --profile monitoring up -d` behave
exactly as before, which is what every `verify_step2..8.py` script still
uses. The full containerized stack is a separate, mutually exclusive way to
run the same project (`docker compose --profile full-stack up -d --build`),
since it binds the identical host ports (8081-8086, 8000, 5173) the host
processes use.

**The Docker networking rule**: container-to-container calls use the
Compose service name, never `localhost`/`host.docker.internal` -
`order-service` calls `http://inventory-service:8085` and
`http://payment-service:8084`; all Kafka clients use `kafka:19092` (the
existing `INTERNAL` listener `kafka-init` already used); `backend` and
`ai-service` reach Prometheus at `http://prometheus:9090`; `ai-service`
reaches the backend at `http://backend:8081`. The one deliberate exception
is the frontend's own `VITE_BACKEND_URL`/`VITE_AI_SERVICE_URL`: since Vite
bakes these into the JavaScript bundle at build time and that bundle runs
in the user's *browser* (outside the Docker network entirely), they must
stay host-published addresses (`http://127.0.0.1:8081`,
`http://127.0.0.1:8000`), passed as Docker build args rather than a runtime
Compose `environment:` block.

Prometheus gained a **second, additive scrape job**
(`simulated-services-docker` in `monitoring/prometheus.yml`) targeting the
four simulators by Docker service name, alongside the untouched
`simulated-services` job (`host.docker.internal`-based, used by the
host-process workflow). Every existing PromQL query in this project
(`PrometheusTelemetry.java`, `generate_dataset.py`, `telemetry.py`) filters
`job="simulated-services"` explicitly, so the new job changes nothing about
what Steps 5-8 see; it just lets Prometheus also monitor the containerized
services when `full-stack` is running.

Startup ordering uses `depends_on: ... condition: service_healthy`
throughout, not bare `depends_on` (which only waits for a container to
*start*, not for the application inside it to be ready) - every service
already had a real, existing HTTP health endpoint suitable for a
`HEALTHCHECK` (`/api/health` for the backend, `/health` for ai-service,
`/actuator/health` for the four simulators and Event Observer, `/` for the
nginx-served frontend); none needed a new endpoint added.

Each Dockerfile is a multi-stage build for the Java services and the
frontend (build tools never reach the final image - only the jar, or only
`dist/`), and a single-stage `python:3.12-slim` image for `ai-service`
(pip installs published wheels; a build stage would remove nothing). All
run as a non-root user except the frontend's nginx master process, which
needs root only to bind port 80 - its request-handling worker processes
already drop to nginx's unprivileged user by nginx's own default config.

`.github/workflows/ci.yml` runs Java tests (matrix, one job per
service), Python tests (`ai-service`), frontend TypeScript/build/tests, a
Docker build for all eight images (never pushed anywhere), and a Compose
config validation - on every push and pull request, with zero required
secrets.

Full details, the exact environment variables, all "how to run it"
commands and known limitations are in
[docker-ci-cd.md](docker-ci-cd.md). `simulated-services/scripts/verify_step9.py`
builds and starts the full-stack profile, verifies it end-to-end (including
one real forced-payment-failure incident scenario entirely inside
containers), and tears it down - see
[step-9-verification.md](step-9-verification.md) for the actual results and
why it cannot run at the same time as the host-process verify scripts.

## Step 10 fault verification and completion

The real-service verifier uses existing payment failure/latency controls,
inventory rejection and a controlled User Service stop. It checks correlated
Kafka events, metric evidence, incident identity, ML ranking, fallback output,
dashboard API CORS and recovery. No new application service or detector rule is
introduced. See [final verification](step-10-verification.md).

The production-shaped Compose topology has ten long-running containers plus a
short-lived Kafka topic initializer. Health checks are local liveness checks,
not a substitute for an end-to-end scenario. The current backend and Python
PromQL still select `job="simulated-services"`, reached through host-published
simulator ports even in full-stack mode. The additional Docker-name scrape job
is separately monitored. This host-gateway dependency is a portability limitation,
not proof of an entirely internal telemetry path.
