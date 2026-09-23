package com.aiincidentinvestigator.simulation.observer;

import jakarta.validation.Validator;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

@Component
public class EventListener {
    private static final Logger log = LoggerFactory.getLogger(EventListener.class);
    private final Validator validator;

    public EventListener(Validator validator) { this.validator = validator; }

    @KafkaListener(topics = "${events.topic:incident-events}")
    public void receive(ConsumerRecord<String, DomainEvent> record) {
        DomainEvent event = record.value();
        if (event == null || !validator.validate(event).isEmpty()
                || !event.correlationId().equals(record.key())) {
            throw new IllegalArgumentException("Invalid event envelope or correlation key");
        }
        log.atInfo().addKeyValue("operation", "EVENT_RECEIVED")
                .addKeyValue("eventId", event.eventId()).addKeyValue("eventType", event.eventType())
                .addKeyValue("schemaVersion", event.schemaVersion())
                .addKeyValue("eventTimestamp", event.timestamp().toString())
                .addKeyValue("correlationId", event.correlationId())
                .addKeyValue("sourceService", event.serviceName()).addKeyValue("entityId", event.entityId())
                .addKeyValue("data", event.data()).addKeyValue("topic", record.topic())
                .addKeyValue("partition", record.partition()).addKeyValue("offset", record.offset())
                .log("Domain event received from Kafka");
    }
}
