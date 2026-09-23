package com.aiincidentinvestigator.incidents;

public interface IncidentLifecyclePublisher {
    void publish(String eventType, Incident incident);
}
