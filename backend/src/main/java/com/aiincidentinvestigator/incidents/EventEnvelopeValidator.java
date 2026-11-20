package com.aiincidentinvestigator.incidents;

/** Validates the envelope independently of detector routing and event age. */
public final class EventEnvelopeValidator {
    private EventEnvelopeValidator() {}

    public static void validate(DomainEvent event) {
        if (event == null || event.schemaVersion() != 1 || event.eventId() == null
                || event.timestamp() == null || blank(event.eventType())
                || blank(event.serviceName()) || blank(event.entityId()) || event.data() == null
                || event.correlationId() == null
                || !event.correlationId().matches("[A-Za-z0-9._:-]{1,128}")) {
            throw new InvalidEventException("Invalid version 1 event envelope");
        }
    }

    public static void validateKey(DomainEvent event, String key) {
        validate(event);
        if (!event.correlationId().equals(key)) {
            throw new InvalidEventException("Correlation key mismatch");
        }
    }

    private static boolean blank(String value) { return value == null || value.isBlank(); }
}
