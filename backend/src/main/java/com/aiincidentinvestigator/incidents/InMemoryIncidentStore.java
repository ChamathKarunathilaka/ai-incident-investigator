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
    private final Map<UUID, List<IncidentHistoryEntry>> changes = new HashMap<>();
    public synchronized List<Incident> list() { return List.copyOf(incidents.values()); }
    public synchronized Optional<Incident> find(UUID id) { return Optional.ofNullable(incidents.get(id)); }
    public synchronized Optional<Incident> active(Incident.Key key) {
        return Optional.ofNullable(active.get(key)).map(incidents::get);
    }
    public synchronized List<IncidentHistoryEntry> history(UUID id) {
        return List.copyOf(changes.getOrDefault(id, List.of()));
    }
    public synchronized Incident create(Incident.Key key, Incident incident) {
        if (!key.equals(keyOf(incident)) || incident.status() != Incident.Status.OPEN || incident.resolvedAt() != null)
            throw new IllegalArgumentException("New incident must be open and match its active key");
        var existing = active(key);
        if (existing.isPresent()) return existing.get();
        if (incidents.containsKey(incident.incidentId()))
            throw new IllegalArgumentException("Incident ID already exists");
        incidents.put(incident.incidentId(), incident);
        active.put(key, incident.incidentId());
        changes.put(incident.incidentId(), new ArrayList<>(List.of(entry(incident, 0,
                IncidentHistoryEntry.ChangeType.CREATED))));
        return incident;
    }
    public synchronized void update(Incident incident) {
        if (!incidents.containsKey(incident.incidentId())) throw new IllegalArgumentException("Unknown incident");
        var previous = incidents.get(incident.incidentId());
        if (previous.status() != Incident.Status.OPEN || incident.status() != Incident.Status.OPEN
                || incident.resolvedAt() != null || !keyOf(previous).equals(keyOf(incident)))
            throw new IllegalArgumentException("Updates must preserve the open incident key; use resolve for resolution");
        incidents.put(incident.incidentId(), incident);
        var history = changes.get(incident.incidentId());
        history.add(entry(incident, history.size(), IncidentHistoryEntry.ChangeType.UPDATED));
    }
    public synchronized Incident resolve(UUID id, Instant now) {
        var old = find(id).orElseThrow();
        if (old.status() == Incident.Status.RESOLVED) return old;
        var resolved = new Incident(id, old.detectedAt(), now, now, old.incidentType(), old.severity(),
                old.affectedService(), old.downstreamService(), old.title(), old.description(),
                Incident.Status.RESOLVED, old.evidence(), old.correlationId(), old.source());
        incidents.put(id, resolved);
        active.values().removeIf(id::equals);
        var history = changes.get(id);
        history.add(entry(resolved, history.size(), IncidentHistoryEntry.ChangeType.RESOLVED));
        return resolved;
    }
    private static Incident.Key keyOf(Incident incident) {
        return new Incident.Key(incident.incidentType(), incident.affectedService(), incident.downstreamService());
    }
    private static IncidentHistoryEntry entry(Incident incident, long revision,
            IncidentHistoryEntry.ChangeType changeType) {
        return new IncidentHistoryEntry(incident.incidentId(), revision, incident.updatedAt(),
                changeType, incident.status(), incident.severity(), incident.description(),
                incident.evidence().size());
    }
}
