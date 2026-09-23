package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

public record Incident(UUID incidentId, Instant detectedAt, Instant updatedAt, Instant resolvedAt,
        Type incidentType, Severity severity, String affectedService, String downstreamService,
        String title, String description, Status status, List<Evidence> evidence,
        String correlationId, Source source) {
    public Incident { evidence = List.copyOf(evidence); }
    public enum Type { SERVICE_UNAVAILABLE, HIGH_ERROR_RATE, HIGH_LATENCY, PAYMENT_FAILURE,
        INVENTORY_FAILURE, ORDER_FAILURE, DOWNSTREAM_FAILURE }
    public enum Severity { MEDIUM, HIGH, CRITICAL }
    public enum Status { OPEN, RESOLVED }
    public enum Source { PROMETHEUS, KAFKA }
    public record Evidence(Instant timestamp, String signal, double value, double threshold,
            long windowSeconds, String details, UUID eventId, String correlationId) {}
    public record Key(Type type, String service, String downstream) {}
}
