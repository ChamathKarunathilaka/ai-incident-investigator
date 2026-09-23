# Payment Service

POST /api/payments accepts orderId, userId (UUIDs) and a positive decimal amount. It stores a SUCCEEDED (201) or FAILED (422) payment. GET /api/payments/{id} retrieves either outcome. PaymentStore owns state; SimulationPolicy applies SIMULATED_LATENCY_MS (0), SIMULATED_FAILURE_RATE (0), and SIMULATED_FORCE_FAILURE (false). A rate of 0.25 deterministically fails every fourth valid payment. Restart to change configuration or reset the sequence. Delay is applied before failure. Health/lookup remain unaffected. No real payments, refunds or idempotency guarantees exist.

## Run and test

Requires JDK 21 and Maven 3.9+. From this directory:

```powershell
mvn.cmd package
mvn.cmd spring-boot:run
```

Use `mvn.cmd test` for tests only; use `mvn` on macOS/Linux.
Tests do not require any other application to be running.
Alternatively run `java -jar target/payment-service-0.1.0-SNAPSHOT.jar`.
Stop the process with Ctrl+C.

Default port: **8084**, override with SERVER_PORT. SERVER_ADDRESS defaults to
127.0.0.1. GET http://127.0.0.1:8084/actuator/health reports liveness.
All data resets on restart.

## Structure

- src/main/java/com/aiincidentinvestigator/simulation/payment/: application,
  controller, business logic and configuration.
- web/: local correlation filter and safe exception handling.
- src/main/resources/application.properties: environment-backed defaults.
- src/test/java/: deterministic automated tests.

Every response carries X-Correlation-ID. JSON console logs include the same ID;
no centralized log collector is installed. Step 4 adds optional Prometheus.

See the [simulator guide](../README.md) for complete request bodies, configuration
variables, status codes, fault recipes, architecture and end-to-end examples.

## Step 3 events

This service now publishes domain events to Kafka alongside its existing HTTP
behavior. EVENTS_ENABLED defaults to true; KAFKA_BOOTSTRAP_SERVERS defaults to
localhost:9092 and KAFKA_EVENT_TOPIC to incident-events. Kafka failures are logged
without changing business results. No durable event outbox is implemented.
See the [event contract](../../docs/events.md) for this service's event types,
correlation propagation, asynchronous delivery and configuration.

GET /actuator/prometheus exposes HTTP/JVM and service-specific metrics.
See [monitoring setup](../../docs/monitoring.md) for metric semantics and Docker scraping.
