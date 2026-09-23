package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;

public record DomainEvent(int schemaVersion, UUID eventId, String eventType, Instant timestamp,
        String correlationId, String serviceName, String entityId, Map<String, Object> data) {}
