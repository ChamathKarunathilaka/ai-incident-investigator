package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.UUID;

public record IncidentHistoryEntry(UUID incidentId, long revision, Instant recordedAt,
        ChangeType changeType, Incident.Status status, Incident.Severity severity,
        String description, int evidenceCount) {
    public enum ChangeType { BASELINE, CREATED, UPDATED, RESOLVED }
}
