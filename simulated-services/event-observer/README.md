# Event Observer

An independent Java 21 / Spring Boot 3.5.16 application that consumes
incident-events and logs its JSON domain events. It does not detect incidents.

## Run

Start Kafka from simulated-services/ with `docker compose up -d`.
From this directory:

```powershell
mvn.cmd package
mvn.cmd spring-boot:run
```

Use `mvn` on macOS/Linux. Tests use serializer/listener unit checks and do not
require a running broker. Stop the application with Ctrl+C.

The observer exposes GET http://127.0.0.1:8086/actuator/health.
Health is liveness only; Kafka may be disconnected while it reports UP.

## Configuration

- SERVER_PORT=8086; SERVER_ADDRESS=127.0.0.1
- KAFKA_BOOTSTRAP_SERVERS=localhost:9092
- KAFKA_EVENT_TOPIC=incident-events
- KAFKA_CONSUMER_GROUP=event-observer-v1

The listener starts without a broker and reconnects when one becomes available.
Only health is exposed over HTTP; there is no event-query API or dashboard.

## Structure

- Application: Spring Boot entry point.
- DomainEvent: validated version-1 JSON envelope, independent of producer classes.
- EventListener: actual Kafka listener; validates and logs each received event.
- ConsumerConfiguration: logs and skips malformed records with no application retry loop.
- src/test/java/: JSON round-trip, correlation, metadata validation and malformed JSON checks.

Offsets are recorded after processing, so redelivery is possible. No deduplication,
dead-letter queue or persistent application store is implemented.

See [event contract](../../docs/events.md) and the [simulator guide](../README.md).
