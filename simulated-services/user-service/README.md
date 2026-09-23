# User Service

Manages users in memory. POST /api/users accepts name and email (201). GET /api/users lists users; GET /api/users/{id} returns a user or 404. IDs are UUIDs; invalid input returns 400. UserController validates and maps HTTP requests; UserStore owns the concurrent map. No uniqueness or authentication is implemented.

## Run and test

Requires JDK 21 and Maven 3.9+. From this directory:

```powershell
mvn.cmd package
mvn.cmd spring-boot:run
```

Use `mvn.cmd test` for tests only; use `mvn` on macOS/Linux.
Tests do not require any other application to be running.
Alternatively run `java -jar target/user-service-0.1.0-SNAPSHOT.jar`.
Stop the process with Ctrl+C.

Default port: **8082**, override with SERVER_PORT. SERVER_ADDRESS defaults to
127.0.0.1. GET http://127.0.0.1:8082/actuator/health reports liveness.
All data resets on restart.

## Structure

- src/main/java/com/aiincidentinvestigator/simulation/user/: application,
  controller, business logic and configuration.
- web/: local correlation filter and safe exception handling.
- src/main/resources/application.properties: environment-backed defaults.
- src/test/java/: deterministic automated tests.

Every response carries X-Correlation-ID. JSON console logs include the same ID;
no centralized log collector is installed. Step 4 adds optional Prometheus.

See the [simulator guide](../README.md) for complete request bodies, configuration
variables, status codes, fault recipes, architecture and end-to-end examples.

GET /actuator/prometheus exposes HTTP/JVM and service-specific metrics.
See [monitoring setup](../../docs/monitoring.md) for metric semantics and Docker scraping.
