package com.aiincidentinvestigator.incidents;

import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class InMemoryIncidentStoreTest {
    private Incident incident(UUID id, String service) {
        return new Incident(id, Fixtures.NOW, Fixtures.NOW, null, Incident.Type.HIGH_LATENCY,
                Incident.Severity.HIGH, service, null, "Latency", "Details", Incident.Status.OPEN,
                List.of(), null, Incident.Source.PROMETHEUS);
    }
    private Incident.Key key(String service) { return new Incident.Key(Incident.Type.HIGH_LATENCY, service, null); }

    @Test void rejectsMismatchedKeyWithoutRecordingHistory() {
        var store = new InMemoryIncidentStore();
        var original = incident(UUID.randomUUID(), "orders");
        assertThrows(IllegalArgumentException.class, () -> store.create(key("payments"), original));
        assertTrue(store.list().isEmpty());
        assertTrue(store.history(original.incidentId()).isEmpty());
    }
    @Test void protectsExistingIdentityAndActiveIndex() {
        var store = new InMemoryIncidentStore();
        var original = incident(UUID.randomUUID(), "orders");
        store.create(key("orders"), original);
        var changed = incident(original.incidentId(), "payments");
        assertThrows(IllegalArgumentException.class, () -> store.create(key("payments"), changed));
        assertThrows(IllegalArgumentException.class, () -> store.update(changed));
        assertEquals(original, store.active(key("orders")).orElseThrow());
        assertEquals(1, store.history(original.incidentId()).size());
    }
    @Test void resolvedIncidentsCannotBeReopenedThroughUpdate() {
        var store = new InMemoryIncidentStore();
        var original = incident(UUID.randomUUID(), "orders");
        store.create(key("orders"), original);
        store.resolve(original.incidentId(), Fixtures.NOW.plusSeconds(1));
        assertThrows(IllegalArgumentException.class, () -> store.update(original));
        assertTrue(store.active(key("orders")).isEmpty());
        assertEquals(2, store.history(original.incidentId()).size());
    }
}
