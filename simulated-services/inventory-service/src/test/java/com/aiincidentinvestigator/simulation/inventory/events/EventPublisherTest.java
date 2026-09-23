package com.aiincidentinvestigator.simulation.inventory.events;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.RejectedExecutionException;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.clients.producer.RecordMetadata;
import org.apache.kafka.common.TopicPartition;
import org.junit.jupiter.api.*;
import org.mockito.ArgumentCaptor;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.support.SendResult;
import org.springframework.kafka.support.serializer.JsonSerializer;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class EventPublisherTest {
    KafkaTemplate<String, DomainEvent> kafka;
    Logger logger;
    ListAppender<ILoggingEvent> logs;

    @BeforeEach
    @SuppressWarnings("unchecked")
    void setup() {
        kafka = mock(KafkaTemplate.class);
        logger = (Logger) LoggerFactory.getLogger(EventPublisher.class);
        logs = new ListAppender<>();
        logs.start();
        logger.addAppender(logs);
        MDC.put("correlationId", "event-test-123");
    }

    @AfterEach
    void cleanup() {
        MDC.clear();
        logger.detachAppender(logs);
        logs.stop();
    }

    private EventPublisher publisher(boolean enabled) {
        return new EventPublisher(kafka, Runnable::run, "inventory-service", "incident-events", enabled);
    }

    private boolean logged(String operation) {
        return logs.list.stream().anyMatch(event -> event.getKeyValuePairs().stream()
                .anyMatch(pair -> pair.key.equals("operation") && pair.value.equals(operation)));
    }

    @Test
    void capturesCompleteEnvelopeBeforeLeavingRequestThreadAndSerializesJson() {
        var pending = new ArrayList<Runnable>();
        var publisher = new EventPublisher(kafka, pending::add, "inventory-service", "incident-events", true);
        var metadata = new RecordMetadata(new TopicPartition("incident-events", 0), 1, 0, 0, 0, 0);
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class))).thenReturn(
                CompletableFuture.completedFuture(new SendResult<>(
                        new ProducerRecord<>("incident-events", "event-test-123", null), metadata)));
        Instant before = Instant.now();
        publisher.publish("ExampleEvent", "entity-123", Map.of("quantity", 2));
        MDC.clear();
        verifyNoInteractions(kafka);
        pending.getFirst().run();
        var captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(kafka).send(eq("incident-events"), eq("event-test-123"), captor.capture());
        var event = captor.getValue();
        assertThat(event.eventId()).isNotNull();
        assertThat(event.timestamp()).isBetween(before, Instant.now());
        assertThat(event.eventType()).isEqualTo("ExampleEvent");
        assertThat(event.correlationId()).isEqualTo("event-test-123");
        assertThat(event.serviceName()).isEqualTo("inventory-service");
        assertThat(event.entityId()).isEqualTo("entity-123");
        assertThat(event.schemaVersion()).isEqualTo(1);
        try (var serializer = new JsonSerializer<DomainEvent>()) {
            String json = new String(serializer.serialize("incident-events", event), java.nio.charset.StandardCharsets.UTF_8);
            assertThat(json).contains("\"correlationId\":\"event-test-123\"", "\"data\":{\"quantity\":2}")
                    .contains("\"timestamp\":\"").doesNotContain("stackTrace");
        }
        assertThat(logged("EVENT_PUBLISHED")).isTrue();
    }

    @Test
    void asynchronousFailureLogsOriginalCorrelationWithoutClaimingSuccess() {
        var future = new CompletableFuture<SendResult<String, DomainEvent>>();
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class))).thenReturn(future);
        publisher(true).publish("ExampleEvent", "id", Map.of());
        MDC.clear();
        future.completeExceptionally(new IllegalStateException("broker unavailable"));
        assertThat(logged("EVENT_PUBLISH_FAILED")).isTrue();
        assertThat(logged("EVENT_PUBLISHED")).isFalse();
        assertThat(logs.list.getLast().getKeyValuePairs()).anyMatch(pair ->
                pair.key.equals("correlationId") && pair.value.equals("event-test-123"));
    }

    @Test
    void synchronousKafkaFailureDoesNotEscapeToBusinessCode() {
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class)))
                .thenThrow(new IllegalStateException("metadata unavailable"));
        assertThatCode(() -> publisher(true).publish("ExampleEvent", "id", Map.of())).doesNotThrowAnyException();
        assertThat(logged("EVENT_PUBLISH_FAILED")).isTrue();
    }

    @Test
    void fullQueueIsObservableAndDoesNotRunOnHttpThread() {
        var publisher = new EventPublisher(kafka, task -> { throw new RejectedExecutionException("full"); },
                "inventory-service", "incident-events", true);
        assertThatCode(() -> publisher.publish("ExampleEvent", "id", Map.of())).doesNotThrowAnyException();
        verifyNoInteractions(kafka);
        assertThat(logged("EVENT_PUBLISH_FAILED")).isTrue();
    }

    @Test
    void disabledPublishingIsExplicitAndDoesNotContactKafka() {
        publisher(false).publish("ExampleEvent", "id", Map.of());
        verifyNoInteractions(kafka);
        assertThat(logged("EVENT_PUBLISH_DISABLED")).isTrue();
    }

    @Test
    void nonHttpCallerGetsCorrelationId() {
        MDC.clear();
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class)))
                .thenReturn(new CompletableFuture<>());
        publisher(true).publish("ExampleEvent", "id", Map.of());
        var captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(kafka).send(eq("incident-events"), anyString(), captor.capture());
        assertThatCode(() -> UUID.fromString(captor.getValue().correlationId())).doesNotThrowAnyException();
    }
}
