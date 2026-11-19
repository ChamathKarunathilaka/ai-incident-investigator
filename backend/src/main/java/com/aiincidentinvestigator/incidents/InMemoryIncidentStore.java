package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.*;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Repository;

@Repository
@Profile("!postgres")
public class InMemoryIncidentStore implements IncidentStore {
    private final Map<UUID, Incident> incidents = new LinkedHashMap<>();
    private final Map<Incident.Key, UUID> active = new HashMap<>();
    public synchronized List<Incident> list() { return List.copyOf(incidents.values()); }
    public synchronized Optional<Incident> find(UUID id) { return Optional.ofNullable(incidents.get(id)); }
    public synchronized Optional<Incident> active(Incident.Key key) {
        return Optional.ofNullable(active.get(key)).map(incidents::get);
    }
    public synchronized Incident create(Incident.Key key, Incident incident) {
        var existing = active(key);
        if (existing.isPresent()) return existing.get();
        incidents.put(incident.incidentId(), incident);
        active.put(key, incident.incidentId());
        return incident;
    }
    public synchronized void update(Incident incident) {
        if (!incidents.containsKey(incident.incidentId())) throw new IllegalArgumentException("Unknown incident");
        incidents.put(incident.incidentId(), incident);
    }
    public synchronized Incident resolve(UUID id, Instant now) {
        var old = find(id).orElseThrow();
        if (old.status() == Incident.Status.RESOLVED) return old;
        var resolved = new Incident(id, old.detectedAt(), now, now, old.incidentType(), old.severity(),
                old.affectedService(), old.downstreamService(), old.title(), old.description(),
                Incident.Status.RESOLVED, old.evidence(), old.correlationId(), old.source());
        incidents.put(id, resolved);
        active.values().removeIf(id::equals);
        return resolved;
    }
}
