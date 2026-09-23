package com.aiincidentinvestigator.simulation.order;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.stereotype.Component;

@Component
public class OrderMetrics {
    private final MeterRegistry registry;
    private final Counter attempts;
    private final Map<String, Counter> outcomes = new HashMap<>();
    private final Map<String, Timer> durations = new HashMap<>();

    public OrderMetrics(MeterRegistry registry) {
        this.registry = registry;
        attempts = registry.counter("simulation.orders.creations");
        for (String outcome : new String[] {"completed", "rejected", "review_required", "error"}) {
            outcomes.put(outcome, registry.counter("simulation.orders.outcomes", "outcome", outcome));
            durations.put(outcome, Timer.builder("simulation.orders.processing")
                    .description("Business processing duration, including downstream calls or simulated delay")
                    .tag("outcome", outcome)
                    .serviceLevelObjectives(Duration.ofMillis(100), Duration.ofMillis(300),
                            Duration.ofSeconds(1), Duration.ofSeconds(3))
                    .register(registry));
        }
    }

    public Timer.Sample started() {
        attempts.increment();
        return Timer.start(registry);
    }

    public void finished(Timer.Sample sample, String outcome) {
        outcomes.get(outcome).increment();
        sample.stop(durations.get(outcome));
    }

    public void downstreamFailed(String operation, DownstreamFailure.Kind reason) {
        // Both values come from fixed internal operations/enums, never request data.
        registry.counter("simulation.orders.downstream.failures",
                "operation", operation, "reason", reason.name()).increment();
    }
}
