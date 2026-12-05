package com.aiincidentinvestigator.incidents;

import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;
import org.springframework.context.annotation.Profile;
import static com.aiincidentinvestigator.incidents.Incident.Type;

@Component
@Profile("!postgres")
public class BusinessEventWindow {
    private ReliabilityMetrics metrics;
    @org.springframework.beans.factory.annotation.Autowired
    public void setReliabilityMetrics(ReliabilityMetrics metrics) { this.metrics = metrics; }
    protected void outcome(ReliabilityMetrics.Outcome outcome) { if (metrics != null) metrics.record(outcome); }
    private final DetectionProperties config;
    private final Clock clock;
    private final Map<UUID, DomainEvent> events = new LinkedHashMap<>();
    private Instant caughtUpAt;
    public BusinessEventWindow(DetectionProperties config, Clock clock) {
        this.config = config;
        this.clock = clock;
    }
    public synchronized void accept(DomainEvent event) {
        EventEnvelopeValidator.validate(event);
        Instant now = clock.instant();
        prune(now);
        if (event.timestamp().isAfter(now) || !event.timestamp().isAfter(now.minusSeconds(config.windowSeconds()))) return;
        if (type(event) != null) outcome(events.putIfAbsent(event.eventId(), event) == null
                ? ReliabilityMetrics.Outcome.ACCEPTED : ReliabilityMetrics.Outcome.DUPLICATE);
    }
    public void accept(DomainEvent event, String topic, int partition, long offset) { accept(event); }
    protected static Type type(DomainEvent event) {
        if ("payment-service".equals(event.serviceName()) && "PaymentFailed".equals(event.eventType())) return Type.PAYMENT_FAILURE;
        if ("inventory-service".equals(event.serviceName()) && "InventoryReservationFailed".equals(event.eventType())) return Type.INVENTORY_FAILURE;
        if ("order-service".equals(event.serviceName())
                && Set.of("OrderRejected", "OrderReviewRequired").contains(event.eventType())) return Type.ORDER_FAILURE;
        return null; // Includes our own lifecycle events: they must never trigger detection.
    }
    private void prune(Instant now) {
        events.values().removeIf(event -> !event.timestamp().isAfter(now.minusSeconds(config.windowSeconds())));
    }
    public synchronized List<DomainEvent> events(Type type, Instant now) {
        prune(now);
        return events.values().stream().filter(event -> type(event) == type)
                .sorted(Comparator.comparing(DomainEvent::timestamp)).toList();
    }
    public synchronized void caughtUp() { caughtUpAt = clock.instant(); }
    public synchronized void unavailable() { caughtUpAt = null; }
    public synchronized boolean canResolve(Instant now) {
        return caughtUpAt != null && Duration.between(caughtUpAt, now).toMillis() <= config.telemetryFreshnessMs();
    }
}
