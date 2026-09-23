package com.aiincidentinvestigator.simulation.inventory.events;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import com.fasterxml.jackson.annotation.JsonFormat;

public record DomainEvent(int schemaVersion, UUID eventId, String eventType,
        @JsonFormat(shape = JsonFormat.Shape.STRING) Instant timestamp,
        String correlationId, String serviceName, String entityId, Map<String, Object> data) {}
