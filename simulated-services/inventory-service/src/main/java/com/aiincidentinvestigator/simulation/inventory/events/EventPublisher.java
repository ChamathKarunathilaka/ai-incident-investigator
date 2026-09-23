package com.aiincidentinvestigator.simulation.inventory.events;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
public class EventPublisher {
    private static final Logger log = LoggerFactory.getLogger(EventPublisher.class);
    private final KafkaTemplate<String, DomainEvent> kafka;
    private final Executor executor;
    private final String serviceName;
    private final String topic;
    private final boolean enabled;

    public EventPublisher(KafkaTemplate<String, DomainEvent> kafka,
            @Qualifier("eventExecutor") Executor executor,
            @Value("${spring.application.name}") String serviceName,
            @Value("${events.topic:incident-events}") String topic,
            @Value("${events.enabled:true}") boolean enabled) {
        this.kafka = kafka;
        this.executor = executor;
        this.serviceName = serviceName;
        this.topic = topic;
        this.enabled = enabled;
    }

    public void publish(String eventType, String entityId, Map<String, Object> data) {
        String correlation = MDC.get("correlationId");
        if (correlation == null) correlation = UUID.randomUUID().toString();
        var event = new DomainEvent(1, UUID.randomUUID(), eventType, Instant.now(),
                correlation, serviceName, entityId, Map.copyOf(data));
        if (!enabled) {
            log.atInfo().addKeyValue("operation", "EVENT_PUBLISH_DISABLED")
                    .addKeyValue("eventId", event.eventId()).addKeyValue("eventType", event.eventType())
                    .addKeyValue("correlationId", event.correlationId()).log("Event publishing is disabled");
            return;
        }
        try {
            // Kafka send can block for metadata. Keep it off the HTTP request thread.
            executor.execute(() -> send(event));
        } catch (RuntimeException exception) {
            failed(event, exception);
        }
    }

    private void send(DomainEvent event) {
        try {
            kafka.send(topic, event.correlationId(), event).whenComplete((result, exception) -> {
                if (exception != null) {
                    failed(event, exception);
                } else {
                    log.atInfo().addKeyValue("operation", "EVENT_PUBLISHED")
                            .addKeyValue("eventId", event.eventId()).addKeyValue("eventType", event.eventType())
                            .addKeyValue("correlationId", event.correlationId()).addKeyValue("entityId", event.entityId())
                            .addKeyValue("topic", topic).addKeyValue("partition", result.getRecordMetadata().partition())
                            .addKeyValue("offset", result.getRecordMetadata().offset())
                            .log("Kafka acknowledged event");
                }
            });
        } catch (RuntimeException exception) {
            failed(event, exception);
        }
    }

    private void failed(DomainEvent event, Throwable exception) {
        log.atError().addKeyValue("operation", "EVENT_PUBLISH_FAILED")
                .addKeyValue("eventId", event.eventId()).addKeyValue("eventType", event.eventType())
                .addKeyValue("correlationId", event.correlationId()).addKeyValue("entityId", event.entityId())
                .addKeyValue("topic", topic).setCause(exception)
                .log("Event was not confirmed by Kafka; business state is unchanged");
    }
}
