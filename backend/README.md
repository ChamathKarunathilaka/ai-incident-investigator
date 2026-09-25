# Backend

Java 21 / Spring Boot 3.5 / Maven. HTTP API foundation plus the Step 5
deterministic incident detection engine.

## Run

From this directory, set `$env:SERVER_PORT = "8081"`, then run
`mvn.cmd spring-boot:run`. On macOS/Linux use
`SERVER_PORT=8081 mvn spring-boot:run`. Project runtime is 8081; Spring
falls back to 8080 only when `SERVER_PORT` is unset.
GET http://127.0.0.1:8081/api/health returns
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

Spring Web, Validation and Spring Kafka are installed. No database exists;
incidents live in memory and are lost on restart. `web/WebConfig.java`
(Step 8) grants CORS to the React dashboard's origin only
(`app.cors.allowed-origins`, no wildcard) on `/api/**`. Health reports
liveness, not readiness.

## Docker (Step 9)

```powershell
docker build -t ai-investigator/backend .
docker run --rm -p 8081:8081 -e KAFKA_BOOTSTRAP_SERVERS=host.docker.internal:9092 ai-investigator/backend
```

`Dockerfile` is a multi-stage build (`maven:3.9-eclipse-temurin-21` ->
`eclipse-temurin:21-jre-alpine`, non-root user); the image defaults
`SERVER_ADDRESS=0.0.0.0`/`SERVER_PORT=8081`. It's normally run as part of
the full stack instead of standalone - see
[../docs/docker-ci-cd.md](../docs/docker-ci-cd.md) and
`../simulated-services/docker-compose.yml`'s `full-stack` profile.
