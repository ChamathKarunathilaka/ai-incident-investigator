package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.*;
import static com.aiincidentinvestigator.incidents.Incident.*;

public class DetectionRules {
    public static final List<String> SERVICES = List.of("user-service", "order-service",
            "payment-service", "inventory-service");
    public record MetricSnapshot(String service, Boolean available, double requests,
            double errors, double durationSeconds, Map<String, Double> downstreamFailures) {}
    public record Decision(Key key, boolean abnormal, Severity severity, Source source,
            String description, List<Evidence> evidence, String correlationId) {}
    private final DetectionProperties config;
    private final Map<String, Instant> unavailableSince = new HashMap<>();
    public DetectionRules(DetectionProperties config) { this.config = config; }

    public List<Decision> metrics(MetricSnapshot sample, Instant now) {
        var decisions = new ArrayList<Decision>();
        if (sample.available() == null) {
            unavailableSince.remove(sample.service());
            return decisions; // Unknown telemetry is neither a fault nor recovery.
        }
        var first = sample.available() ? null : unavailableSince.computeIfAbsent(sample.service(), key -> now);
        if (sample.available()) unavailableSince.remove(sample.service());
        if (sample.available() || now.toEpochMilli() - first.toEpochMilli() >= config.unhealthyDurationMs()) {
            decisions.add(decision(Type.SERVICE_UNAVAILABLE, sample.service(), null, !sample.available(),
                    Severity.CRITICAL, "Prometheus scrape availability (not downstream readiness)",
                    sample.available() ? 1 : 0, 0, now));
        }
        if (!sample.available()) return decisions;
        boolean sufficient = sample.requests() >= config.minimumRequests();
        double errorRate = sample.requests() > 0 ? sample.errors() / sample.requests() : 0;
        double latency = sample.requests() > 0 ? sample.durationSeconds() * 1000 / sample.requests() : 0;
        decisions.add(decision(Type.HIGH_ERROR_RATE, sample.service(), null,
                sufficient && errorRate > config.errorRateThreshold(), Severity.HIGH,
                "HTTP 5xx fraction over the rolling window; excludes Actuator", errorRate,
                config.errorRateThreshold(), now));
        decisions.add(decision(Type.HIGH_LATENCY, sample.service(), null,
                sufficient && latency > config.latencyThresholdMs(), Severity.MEDIUM,
                "Mean HTTP response duration in milliseconds; excludes Actuator", latency,
                config.latencyThresholdMs(), now));
        if (sample.service().equals("order-service")) {
            for (String dependency : List.of("payment-service", "inventory-service")) {
                double count = sample.downstreamFailures().getOrDefault(dependency, 0d);
                decisions.add(decision(Type.DOWNSTREAM_FAILURE, sample.service(), dependency,
                        count >= config.downstreamFailureThreshold(), Severity.HIGH,
                        "Estimated downstream failure increase over the rolling window", count,
                        config.downstreamFailureThreshold(), now));
            }
        }
        return decisions;
    }

    private Decision decision(Type type, String service, String downstream, boolean abnormal,
            Severity severity, String description, double value, double threshold, Instant now) {
        return new Decision(new Key(type, service, downstream), abnormal, severity, Source.PROMETHEUS,
                description, List.of(new Evidence(now, type.name(), value, threshold,
                config.windowSeconds(), description, null, null)), null);
    }

    public Decision business(Type type, String service, List<DomainEvent> events, Instant now) {
        int threshold = switch (type) {
            case PAYMENT_FAILURE -> config.paymentFailureThreshold();
            case INVENTORY_FAILURE -> config.inventoryFailureThreshold();
            case ORDER_FAILURE -> config.orderFailureThreshold();
            default -> throw new IllegalArgumentException("Not a business rule");
        };
        String correlation = events.isEmpty() ? null : events.getLast().correlationId();
        var evidence = new ArrayList<Evidence>();
        evidence.add(new Evidence(now, type.name(), events.size(), threshold, config.windowSeconds(),
                "Distinct Kafka event IDs in rolling event-time window", null, correlation));
        events.stream().skip(Math.max(0, events.size() - 10)).forEach(event ->
                evidence.add(new Evidence(event.timestamp(), event.eventType(), 1, threshold,
                        config.windowSeconds(), "entityId=" + event.entityId() + "; data=" + event.data(),
                        event.eventId(), event.correlationId())));
        return new Decision(new Key(type, service, null), events.size() >= threshold, Severity.HIGH,
                Source.KAFKA, "Repeated " + type.name().toLowerCase(Locale.ROOT).replace('_', ' '),
                evidence, correlation);
    }
}
