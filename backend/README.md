# Backend

Java 21 / Spring Boot 3.5 / Maven. HTTP API foundation plus the Step 5
deterministic incident detection engine.

## Run

From this directory: `mvn.cmd spring-boot:run` (use `mvn` on macOS/Linux).
GET http://127.0.0.1:8080/api/health returns
`{"status":"UP","service":"backend"}` with HTTP 200.

Build: `mvn.cmd package`.
Run the packaged app: `java -jar target/backend-0.1.0-SNAPSHOT.jar`.
Test: `mvn.cmd test`.

Incident detection needs a reachable Prometheus (default
http://127.0.0.1:9090) and Kafka broker (default localhost:9092, topic
`incident-events`) to do anything useful; see
[../docs/incident-detection.md](../docs/incident-detection.md) for
configuration and manual verification, and
[../simulated-services/docker-compose.yml](../simulated-services/docker-compose.yml)
to start both locally.

## Structure and configuration

The root package `com.aiincidentinvestigator` contains the application entry
point. The `health` feature owns its controller and response record. The
`incidents` feature package owns the `Incident` domain model, the
Prometheus/Kafka telemetry adapters, `DetectionRules`/`IncidentDetectionEngine`,
the in-memory `IncidentStore`, and the `/api/incidents` controller.
`src/main/resources/application.properties` sets the application name,
environment-overridable SERVER_PORT / SERVER_ADDRESS, `incident-detection.*`
thresholds, and Kafka client settings.

Spring Web, Validation and Spring Kafka are installed. No database or
cross-service HTTP calls exist yet; incidents live in memory and are lost on
restart. Future investigation code will be another feature package here.
Health reports liveness, not readiness.
