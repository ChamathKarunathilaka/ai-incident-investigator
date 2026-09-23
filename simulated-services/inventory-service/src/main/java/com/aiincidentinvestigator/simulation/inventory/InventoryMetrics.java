package com.aiincidentinvestigator.simulation.inventory;

import java.util.Map;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

@Component
public class InventoryMetrics {
    private final Counter attempts;
    private final Counter reserved;
    private final Counter reused;
    private final Counter released;
    private final Map<String, Counter> failures;

    public InventoryMetrics(MeterRegistry registry) {
        attempts = registry.counter("simulation.inventory.reservation.attempts");
        reserved = registry.counter("simulation.inventory.reservation.successes");
        reused = registry.counter("simulation.inventory.reservation.reuses");
        released = registry.counter("simulation.inventory.releases");
        failures = Map.of(
                "INSUFFICIENT_INVENTORY", registry.counter("simulation.inventory.reservation.failures",
                        "reason", "INSUFFICIENT_INVENTORY"),
                "PRODUCT_NOT_FOUND", registry.counter("simulation.inventory.reservation.failures",
                        "reason", "PRODUCT_NOT_FOUND"),
                "RESERVATION_CONFLICT", registry.counter("simulation.inventory.reservation.failures",
                        "reason", "RESERVATION_CONFLICT"),
                "OTHER", registry.counter("simulation.inventory.reservation.failures", "reason", "OTHER"));
    }

    public void attempted() { attempts.increment(); }
    public void reserved() { reserved.increment(); }
    public void reused() { reused.increment(); }
    public void released() { released.increment(); }
    public void failed(String reason) { failures.getOrDefault(reason, failures.get("OTHER")).increment(); }
}
