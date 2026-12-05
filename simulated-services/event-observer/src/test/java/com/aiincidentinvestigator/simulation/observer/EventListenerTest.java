package com.aiincidentinvestigator.simulation.observer;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import jakarta.validation.Validation;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.support.serializer.JsonDeserializer;
import org.springframework.kafka.support.serializer.JsonSerializer;
import static org.assertj.core.api.Assertions.*;

class EventListenerTest {
    @Test void rawDecoderPreservesCompatibilityWithAdditionalEnvelopeFields() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            String json = """
                {"schemaVersion":1,"eventId":"11111111-1111-1111-1111-111111111111",
                 "eventType":"FutureEvent","timestamp":"2026-11-20T00:00:00Z",
                 "correlationId":"corr","serviceName":"payment-service","entityId":"id",
                 "data":{},"additionalField":"allowed"}
                """;
            assertThatCode(() -> new EventListener(factory.getValidator()).receiveRaw(
                    new ConsumerRecord<>("incident-events", 0, 0, "corr", json))).doesNotThrowAnyException();
        }
    }
    @Test void acceptsLifecycleEntityKeyAndKeepsCorrelationMetadata() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var event = new DomainEvent(1, UUID.randomUUID(), "IncidentResolved", Instant.now(),
                    "original-request", "incident-detector", "incident-id", Map.of());
            assertThatCode(() -> new EventListener(factory.getValidator()).receive(new ConsumerRecord<>(
                    "incident-events", 0, 0, "incident-id", event))).doesNotThrowAnyException();
        }
    }
    @Test void invalidCorrelationIsClassifiedAsPermanent() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var listener = new EventListener(factory.getValidator());
            var event = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", Instant.now(),
                    "invalid key", "payment-service", "id", Map.of());
            assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>(
                    "incident-events", 0, 0, "invalid key", event)))
                    .isInstanceOf(InvalidEventException.class);
        }
    }
    @Test
    void deserializesEnvelopeWithoutProducerJavaClassHeadersAndLogsCorrelation() {
        var event = new DomainEvent(1, UUID.randomUUID(), "OrderCompleted", Instant.now(),
                "observer-test-123", "order-service", UUID.randomUUID().toString(), Map.of("status", "COMPLETED"));
        try (var serializer = new JsonSerializer<DomainEvent>();
             var deserializer = new JsonDeserializer<>(DomainEvent.class, false);
             var factory = Validation.buildDefaultValidatorFactory()) {
            var headers = new RecordHeaders();
            headers.add("__TypeId__", "untrusted.producer.Class".getBytes(java.nio.charset.StandardCharsets.UTF_8));
            var decoded = deserializer.deserialize("incident-events", headers, serializer.serialize("incident-events", event));
            assertThat(decoded).isEqualTo(event);
            var logger = (Logger) LoggerFactory.getLogger(EventListener.class);
            var logs = new ListAppender<ILoggingEvent>();
            logs.start();
            logger.addAppender(logs);
            try {
                new EventListener(factory.getValidator()).receive(
                        new ConsumerRecord<>("incident-events", 1, 4, event.correlationId(), decoded));
                assertThat(logs.list).hasSize(1);
                assertThat(logs.list.getFirst().getKeyValuePairs()).anyMatch(pair ->
                        pair.key.equals("correlationId") && pair.value.equals("observer-test-123"));
                assertThat(logs.list.getFirst().getKeyValuePairs()).anyMatch(pair ->
                        pair.key.equals("operation") && pair.value.equals("EVENT_RECEIVED"));
            } finally {
                logger.detachAppender(logs);
                logs.stop();
            }
        }
    }

    @Test
    void rejectsIncompleteEnvelopeAndMismatchedKafkaKey() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var listener = new EventListener(factory.getValidator());
            var incomplete = new DomainEvent(1, null, "", null, "", "", "", null);
            assertThatThrownBy(() -> listener.receive(
                    new ConsumerRecord<>("incident-events", 0, 0, "key", incomplete)))
                    .isInstanceOf(IllegalArgumentException.class);
            var valid = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", Instant.now(),
                    "corr-1", "payment-service", "payment-1", Map.of());
            assertThatThrownBy(() -> listener.receive(
                    new ConsumerRecord<>("incident-events", 0, 0, "wrong-key", valid)))
                    .isInstanceOf(IllegalArgumentException.class);
        }
    }

    @Test
    void malformedJsonFailsDeserialization() {
        try (var deserializer = new JsonDeserializer<>(DomainEvent.class, false)) {
            assertThatThrownBy(() -> deserializer.deserialize("incident-events",
                    "not-json".getBytes(java.nio.charset.StandardCharsets.UTF_8)))
                    .isInstanceOf(org.apache.kafka.common.errors.SerializationException.class);
        }
    }
}
