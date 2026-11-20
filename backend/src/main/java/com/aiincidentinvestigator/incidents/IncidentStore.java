package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface IncidentStore {
    default boolean lifecycleEventsEnqueued() { return false; }
    List<Incident> list();
    Optional<Incident> find(UUID id);
    Optional<Incident> active(Incident.Key key);
    List<IncidentHistoryEntry> history(UUID id);
    Incident create(Incident.Key key, Incident incident);
    void update(Incident incident);
    Incident resolve(UUID id, Instant now);
}
