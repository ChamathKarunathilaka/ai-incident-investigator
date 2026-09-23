package com.aiincidentinvestigator.simulation.payment;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import com.aiincidentinvestigator.simulation.payment.events.EventPublisher;
import io.micrometer.core.instrument.MockClock;
import io.micrometer.core.instrument.simple.SimpleConfig;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class PaymentTimingTest {
    @Test
    void processingTimerIncludesArtificialDelayWithoutSleeping() {
        var clock = new MockClock();
        var registry = new SimpleMeterRegistry(SimpleConfig.DEFAULT, clock);
        try {
            var simulation = new SimulationPolicy(new SimulationProperties(2000, BigDecimal.ZERO, false),
                    ms -> clock.add(Duration.ofMillis(ms)));
            var store = new PaymentStore(simulation, mock(EventPublisher.class), new PaymentMetrics(registry));
            store.process(new PaymentController.CreatePayment(UUID.randomUUID(), UUID.randomUUID(), BigDecimal.TEN));
            var timer = registry.get("simulation.payments.processing").tag("outcome", "succeeded").timer();
            assertThat(timer.count()).isEqualTo(1);
            assertThat(timer.totalTime(TimeUnit.SECONDS)).isEqualTo(2);
        } finally {
            registry.close();
        }
    }

    @Test
    void interruptedProcessingRecordsItsOwnOutcomeAndPreservesInterrupt() {
        var registry = new SimpleMeterRegistry();
        try {
            var simulation = new SimulationPolicy(new SimulationProperties(0, BigDecimal.ZERO, false),
                    ms -> { throw new InterruptedException("test"); });
            var store = new PaymentStore(simulation, mock(EventPublisher.class), new PaymentMetrics(registry));
            try {
                assertThatThrownBy(() -> store.process(new PaymentController.CreatePayment(
                        UUID.randomUUID(), UUID.randomUUID(), BigDecimal.TEN)))
                        .isInstanceOf(com.aiincidentinvestigator.simulation.payment.web.ApiException.class);
                assertThat(Thread.currentThread().isInterrupted()).isTrue();
                assertThat(registry.get("simulation.payments.outcomes").tag("outcome", "interrupted").counter().count()).isEqualTo(1);
                assertThat(registry.get("simulation.payments.processing").tag("outcome", "interrupted").timer().count()).isEqualTo(1);
            } finally {
                Thread.interrupted();
            }
        } finally {
            registry.close();
        }
    }
}
