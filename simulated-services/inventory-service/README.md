# Inventory Service

Seeds SKU-001 and SKU-002 with INVENTORY_INITIAL_STOCK units each (default 10). GET /api/inventory/{productId} reads available stock. POST /api/inventory/{productId}/reserve accepts reservationId (UUID) and quantity. POST /api/inventory/{productId}/release accepts reservationId and restores its original quantity once. InventoryStore serializes checks/mutations, prevents overselling and makes repeated release safe. Unknown products/reservations return 404; insufficient stock or reservation conflicts return 409. No product creation API exists.

## Run and test

Requires JDK 21 and Maven 3.9+. From this directory:

```powershell
mvn.cmd package
mvn.cmd spring-boot:run
```

Use `mvn.cmd test` for tests only; use `mvn` on macOS/Linux.
Tests do not require any other application to be running.
Alternatively run `java -jar target/inventory-service-0.1.0-SNAPSHOT.jar`.
Stop the process with Ctrl+C.

Default port: **8085**, override with SERVER_PORT. SERVER_ADDRESS defaults to
127.0.0.1. GET http://127.0.0.1:8085/actuator/health reports liveness.
All data resets on restart.

## Structure

- src/main/java/com/aiincidentinvestigator/simulation/inventory/: application,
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
