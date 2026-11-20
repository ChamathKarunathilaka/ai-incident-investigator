package com.aiincidentinvestigator.incidents;

import java.util.Map;
import java.util.UUID;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.springframework.jdbc.core.JdbcTemplate;

/** Called inside the incident transaction, never as an after-commit callback. */
final class IncidentOutbox {
    private static final ObjectMapper MAPPER = new ObjectMapper().registerModule(new JavaTimeModule())
            .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
    private IncidentOutbox() {}

    static void enqueue(JdbcTemplate jdbc, Incident incident, long revision, String eventType) {
        String correlation = incident.correlationId() == null ? incident.incidentId().toString() : incident.correlationId();
        var event = new DomainEvent(1, UUID.randomUUID(), eventType, incident.updatedAt(), correlation,
                "incident-detector", incident.incidentId().toString(), Map.of(
                    "incidentType", incident.incidentType(), "status", incident.status(),
                    "affectedService", incident.affectedService(), "severity", incident.severity(),
                    "source", incident.source()));
        try {
            jdbc.update("""
                INSERT INTO incident_app.incident_outbox
                    (event_id, incident_id, revision, event_type, message_key, payload)
                VALUES (?, ?, ?, ?, ?, ?)
                """, event.eventId(), incident.incidentId(), revision, eventType, incident.incidentId().toString(),
                    MAPPER.writeValueAsString(event));
        } catch (JsonProcessingException error) {
            throw new IllegalStateException("Cannot serialize incident lifecycle event", error);
        }
    }
}
