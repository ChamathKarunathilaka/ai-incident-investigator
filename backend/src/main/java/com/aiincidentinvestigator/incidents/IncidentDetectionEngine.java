package com.aiincidentinvestigator.incidents;

import java.time.*;
import java.util.*;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import static com.aiincidentinvestigator.incidents.Incident.*;

@Component
public class IncidentDetectionEngine {
    private final DetectionProperties config;
    private final DetectionRules rules;
    private final PrometheusTelemetry telemetry;
    private final BusinessEventWindow events;
    private final IncidentStore store;
    private final IncidentLifecyclePublisher publisher;
    private final Clock clock;
    public IncidentDetectionEngine(DetectionProperties config, DetectionRules rules, PrometheusTelemetry telemetry,
            BusinessEventWindow events, IncidentStore store, IncidentLifecyclePublisher publisher, Clock clock) {
        this.config = config; this.rules = rules; this.telemetry = telemetry;
        this.events = events; this.store = store; this.publisher = publisher; this.clock = clock;
    }
    @Scheduled(fixedDelayString = "${incident-detection.evaluation-interval-ms}",
            initialDelayString = "${incident-detection.evaluation-interval-ms}")
    public synchronized void evaluate() {
        if (!config.enabled()) return;
        Instant now = clock.instant();
        try {
            for (var sample : telemetry.read()) rules.metrics(sample, now).forEach(this::apply);
        } catch (RuntimeException error) {
            for (String service : DetectionRules.SERVICES)
                rules.metrics(new DetectionRules.MetricSnapshot(service, null, 0, 0, 0, Map.of()), now);
            LoggerFactory.getLogger(getClass()).atWarn().setCause(error)
                    .log("Prometheus telemetry unavailable; metric incidents remain unchanged");
        }
        for (var entry : Map.of(Type.PAYMENT_FAILURE, "payment-service",
                Type.INVENTORY_FAILURE, "inventory-service", Type.ORDER_FAILURE, "order-service").entrySet()) {
            var decision = rules.business(entry.getKey(), entry.getValue(), events.events(entry.getKey(), now), now);
            if (decision.abnormal() || events.canResolve(now)) apply(decision);
        }
    }
    synchronized void apply(DetectionRules.Decision decision) {
        Instant now = clock.instant();
        var existing = store.active(decision.key());
        if (!decision.abnormal()) {
            existing.ifPresent(incident -> {
                var resolved = store.resolve(incident.incidentId(), now);
                if (!store.lifecycleEventsEnqueued()) publisher.publish("IncidentResolved", resolved);
            });
            return;
        }
        Incident old = existing.orElse(null);
        var incident = new Incident(old == null ? UUID.randomUUID() : old.incidentId(),
                old == null ? now : old.detectedAt(), now, null, decision.key().type(), decision.severity(),
                decision.key().service(), decision.key().downstream(),
                decision.key().type().name().replace('_', ' ') + ": " + decision.key().service(),
                decision.description(), Status.OPEN, decision.evidence(), decision.correlationId(), decision.source());
        if (old == null) {
            var stored = store.create(decision.key(), incident);
            if (!store.lifecycleEventsEnqueued() && stored.incidentId().equals(incident.incidentId()))
                publisher.publish("IncidentDetected", stored);
        } else store.update(incident);
    }
}
