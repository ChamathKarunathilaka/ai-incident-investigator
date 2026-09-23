package com.aiincidentinvestigator.simulation.payment;

import java.math.BigDecimal;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

@Component
public class SimulationPolicy {
    @FunctionalInterface
    interface Sleeper { void sleep(long milliseconds) throws InterruptedException; }

    private final SimulationProperties properties;
    private final Sleeper sleeper;
    private BigDecimal accumulatedFailures = BigDecimal.ZERO;

    @Autowired
    public SimulationPolicy(SimulationProperties properties) {
        this(properties, Thread::sleep);
    }

    SimulationPolicy(SimulationProperties properties, Sleeper sleeper) {
        this.properties = properties;
        this.sleeper = sleeper;
    }

    public void delay() throws InterruptedException {
        sleeper.sleep(properties.latencyMs());
    }

    // Deterministic schedule: 0.25 fails every fourth valid payment after restart.
    public synchronized boolean shouldFail() {
        if (properties.forceFailure()) return true;
        accumulatedFailures = accumulatedFailures.add(properties.failureRate());
        if (accumulatedFailures.compareTo(BigDecimal.ONE) >= 0) {
            accumulatedFailures = accumulatedFailures.subtract(BigDecimal.ONE);
            return true;
        }
        return false;
    }
}
