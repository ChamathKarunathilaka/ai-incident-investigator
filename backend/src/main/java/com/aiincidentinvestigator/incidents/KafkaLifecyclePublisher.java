package com.aiincidentinvestigator.incidents;

import java.time.Clock;
import java.util.*;
import java.util.concurrent.Executor;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.*;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
public class KafkaLifecyclePublisher implements IncidentLifecyclePublisher {
    private final KafkaTemplate<String, String> kafka;
    private final ObjectMapper mapper;
    private final Executor executor;
    private final Clock clock;
    private final String topic;
    public KafkaLifecyclePublisher(KafkaTemplate<String, String> kafka, ObjectMapper mapper,
            @Qualifier("incidentEventExecutor") Executor executor, Clock clock,
            @Value("${events.topic}") String topic) {
        this.kafka = kafka; this.mapper = mapper; this.executor = executor; this.clock = clock; this.topic = topic;
    }
    @Override public void publish(String eventType, Incident incident) {
        String correlation = incident.correlationId() == null ? incident.incidentId().toString() : incident.correlationId();
        var event = new DomainEvent(1, UUID.randomUUID(), eventType, clock.instant(), correlation,
                "incident-detector", incident.incidentId().toString(), Map.of(
                "incidentType", incident.incidentType(), "status", incident.status(),
                "affectedService", incident.affectedService(), "severity", incident.severity(),
                "source", incident.source()));
        try {
            executor.execute(() -> {
                try {
                    kafka.send(topic, incident.incidentId().toString(), mapper.writeValueAsString(event)).whenComplete((result, error) -> {
                        if (error != null) failed(event, error);
                        else LoggerFactory.getLogger(getClass()).atInfo()
                                .addKeyValue("eventId", event.eventId()).addKeyValue("eventType", eventType)
                                .addKeyValue("incidentId", incident.incidentId()).addKeyValue("correlationId", correlation)
                                .log("Incident event acknowledged by Kafka");
                    });
                } catch (Exception error) { failed(event, error); }
            });
        } catch (RuntimeException error) { failed(event, error); }
    }
    private void failed(DomainEvent event, Throwable error) {
        LoggerFactory.getLogger(getClass()).atError().addKeyValue("eventId", event.eventId())
                .addKeyValue("eventType", event.eventType()).setCause(error)
                .log("Incident event delivery failed; incident state remains in its configured store");
    }
}
