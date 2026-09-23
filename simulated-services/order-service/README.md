# Order Service

POST /api/orders accepts userId, productId, quantity and total amount. GET /api/orders/{id} returns stored outcomes. OrderWorkflow reserves inventory, processes payment and completes the order (201). Inventory rejection stops the workflow; payment rejection triggers stock release (422). Timeout returns 504 / REVIEW_REQUIRED because the payment might finish later. Release failure returns 502 / REVIEW_REQUIRED. DownstreamGateway encapsulates HTTP contracts, safe error mapping and bounded timeouts. User existence is not checked. There are no automatic retries or distributed transactions.

## Run and test

Requires JDK 21 and Maven 3.9+. From this directory:

```powershell
mvn.cmd package
mvn.cmd spring-boot:run
```

Use `mvn.cmd test` for tests only; use `mvn` on macOS/Linux.
Tests do not require any other application to be running.
Alternatively run `java -jar target/order-service-0.1.0-SNAPSHOT.jar`.
Stop the process with Ctrl+C.

Default port: **8083**, override with SERVER_PORT. SERVER_ADDRESS defaults to
127.0.0.1. GET http://127.0.0.1:8083/actuator/health reports liveness.
All data resets on restart.

## Structure

- src/main/java/com/aiincidentinvestigator/simulation/order/: application,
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
