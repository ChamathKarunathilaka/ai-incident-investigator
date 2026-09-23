# Architecture decisions - Steps 1 through 3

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
  Actuator exposes only health. There is no centralized log collection or metrics
  backend.
- All services bind to loopback by default. URLs, ports, timeout and payment fault
  settings are configuration-driven. No secrets are needed.

## Future architecture

Java will own the public incident/evidence API and investigation orchestration.
Python will own ML inference and LLM reports, called by Java over HTTP/JSON.
React will call the Java investigation backend. Simulators now emit events through
Kafka to Event Observer. PostgreSQL, incident detection, monitoring, ML, LLMs,
broader Docker deployment and CI/CD remain unimplemented.

The incident and investigation modules will initially be feature packages in one
backend application, not separate deployables. API/event contracts and integrations
will be designed in their respective steps.

The current specifications take precedence over the original draft roadmap:
simulators are Step 2, Kafka is Step 3, and persistence remains deferred. See the root README's revised
ten-step plan and [simulator guide](../simulated-services/README.md).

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
    Kafka -.-> Future["Future monitoring / incident detection / AI"]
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
