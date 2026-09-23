# Backend

Java 21 / Spring Boot 3.5 / Maven HTTP API foundation.

## Run

From this directory: `mvn.cmd spring-boot:run` (use `mvn` on macOS/Linux).
GET http://127.0.0.1:8080/api/health returns
`{"status":"UP","service":"backend"}` with HTTP 200.

Build: `mvn.cmd package`.
Run the packaged app: `java -jar target/backend-0.1.0-SNAPSHOT.jar`.

## Structure and configuration

The root package `com.aiincidentinvestigator` contains the application entry
point. The `health` feature owns its controller and response record.
`src/main/resources/application.properties` sets the application name and
environment-overridable SERVER_PORT / SERVER_ADDRESS.

Only Spring Web is installed. No database, Actuator, messaging, detection,
or cross-service calls exist. Future incident and investigation code will be
feature packages here. Add persistence and tests with actual domain behavior.
Health reports liveness, not readiness.
