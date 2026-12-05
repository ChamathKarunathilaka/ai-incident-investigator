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
the profile-selected `IncidentStore`, and the `/api/incidents` controller.
`src/main/resources/application.properties` sets the application name,
environment-overridable SERVER_PORT / SERVER_ADDRESS, `incident-detection.*`
thresholds, and Kafka client settings.

Spring Web, Validation, Spring Kafka, Spring JDBC, Flyway, and the PostgreSQL
driver are installed. The default `IncidentStore` still lives in memory, so incidents are
lost on restart. The `postgres` profile migrates the `incident_app` schema and
uses `PostgresIncidentStore` to retain incidents and evidence across restarts.
`web/WebConfig.java` (Step 8) grants CORS to the React dashboard's origin only
(`app.cors.allowed-origins`, no wildcard) on `/api/**`. Health reports
liveness, not readiness.
`GET /api/ready` reports readiness: memory mode returns 200 without a database;
PostgreSQL mode checks all persistence tables and returns 503 when unavailable.
Database connection and socket waits are bounded to five seconds. Docker and
Compose use this endpoint before allowing dependent services to start.

## PostgreSQL persistence (Day 1, steps 2 and 3)

Start the optional PostgreSQL service as described in
[../docs/docker-ci-cd.md](../docs/docker-ci-cd.md). Set `POSTGRES_PASSWORD`
and run the backend with `SPRING_PROFILES_ACTIVE=postgres` to apply the schema.
`POSTGRES_JDBC_URL` defaults to
`jdbc:postgresql://127.0.0.1:5432/ai_incident_investigator`; set it to
`jdbc:postgresql://postgres:5432/ai_incident_investigator` when running the
backend on the Compose network. `POSTGRES_USER` defaults to `ai_investigator`.
Without the profile, Flyway is disabled and the backend uses
`InMemoryIncidentStore` without a database.

`src/main/resources/db/migration/V1__create_incident_tables.sql` creates
`incident_app.incidents` and `incident_app.incident_evidence`. Flyway records
applied versions in `incident_app.flyway_schema_history`. The schema stores
incident snapshots and ordered evidence; it checks valid incident states and
enforces at most one open incident per detector key. The `revision` column is
incremented on incident updates and resolution. `PostgresIncidentStore` writes
incident snapshots and their ordered evidence in one database transaction;
the unique open-incident index also prevents duplicate active incidents across
backend processes. Reads through `/api/incidents` use the selected store.
Never edit an applied migration; add a new version for subsequent changes.
`V2__create_investigation_results.sql` adds structured JSONB investigation
results with a foreign key to the incident. The AI service can use this table
when `INVESTIGATION_STORE=postgres` is selected.
`V3__create_prediction_snapshots.sql` stores append-only model results and
feature snapshots for explicitly recorded incident predictions.
`V4__create_incident_history.sql` adds an append-only lifecycle record.
`GET /api/incidents/{id}/history` returns creation, update, and resolution
entries in revision order. Incidents already present when V4 is first applied
receive one `BASELINE` entry for their current state; earlier transitions
cannot be reconstructed.

Run the PostgreSQL integration test with `POSTGRES_TEST_URL`,
`POSTGRES_TEST_USER`, and `POSTGRES_TEST_PASSWORD` set:
`mvn -B -q -Dtest=IncidentSchemaMigrationTest,PostgresIncidentStoreTest test`.
Both tests are skipped during ordinary backend tests when `POSTGRES_TEST_URL`
is unset. CI runs them against a temporary PostgreSQL service.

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
