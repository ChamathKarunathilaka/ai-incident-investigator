package com.aiincidentinvestigator.incidents;
import java.time.*;
import java.util.*;
class Fixtures {
    static final Instant NOW = Instant.parse("2026-09-23T10:00:00Z");
    static final Clock CLOCK = Clock.fixed(NOW, ZoneOffset.UTC);
    static DetectionProperties config() { return new DetectionProperties(true, 1000, 60, .2, 5, 1000, 3, 3, 3, 3, 15000, 15000, "http://localhost:9090"); }
    static DomainEvent event(String type, String service, String correlation) {
        return new DomainEvent(1, UUID.randomUUID(), type, NOW, correlation, service, UUID.randomUUID().toString(), Map.of("reason", "TEST"));
    }
}
