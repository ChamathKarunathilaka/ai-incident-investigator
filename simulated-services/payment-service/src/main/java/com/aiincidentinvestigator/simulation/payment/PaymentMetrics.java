package com.aiincidentinvestigator.simulation.payment;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.stereotype.Component;

@Component
public class PaymentMetrics {
    private final MeterRegistry registry;
    private final Counter attempts;
    private final Map<String, Counter> outcomes = new HashMap<>();
    private final Map<String, Timer> durations = new HashMap<>();

    public PaymentMetrics(MeterRegistry registry) {
        this.registry = registry;
        attempts = registry.counter("simulation.payments.attempts");
        for (String outcome : new String[] {"succeeded", "failed", "interrupted", "error"}) {
            outcomes.put(outcome, registry.counter("simulation.payments.outcomes", "outcome", outcome));
            durations.put(outcome, Timer.builder("simulation.payments.processing")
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
}
