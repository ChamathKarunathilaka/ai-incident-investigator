package com.aiincidentinvestigator.simulation.payment;

import java.math.BigDecimal;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;
import jakarta.validation.Validation;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;

class SimulationPolicyTest {
    @Test
    void quarterRateFailsEveryFourthOperation() {
        var policy = new SimulationPolicy(new SimulationProperties(0, new BigDecimal("0.25"), false), ms -> {});
        for (int i = 1; i <= 12; i++) assertThat(policy.shouldFail()).isEqualTo(i % 4 == 0);
    }

    @Test
    void zeroFullAndForcedRatesAreDeterministic() {
        var none = new SimulationPolicy(new SimulationProperties(0, BigDecimal.ZERO, false), ms -> {});
        var all = new SimulationPolicy(new SimulationProperties(0, BigDecimal.ONE, false), ms -> {});
        var forced = new SimulationPolicy(new SimulationProperties(0, BigDecimal.ZERO, true), ms -> {});
        for (int i = 0; i < 10; i++) {
            assertThat(none.shouldFail()).isFalse();
            assertThat(all.shouldFail()).isTrue();
            assertThat(forced.shouldFail()).isTrue();
        }
    }

    @Test
    void configuredDelayIsAppliedWithoutRealSleeping() {
        var slept = new AtomicLong(-1);
        var policy = new SimulationPolicy(new SimulationProperties(2000, BigDecimal.ZERO, false), slept::set);
        var store = new PaymentStore(policy, org.mockito.Mockito.mock(com.aiincidentinvestigator.simulation.payment.events.EventPublisher.class), new PaymentMetrics(new io.micrometer.core.instrument.simple.SimpleMeterRegistry()));
        assertThat(store.process(new PaymentController.CreatePayment(UUID.randomUUID(), UUID.randomUUID(),
                new BigDecimal("10"))).status()).isEqualTo("SUCCEEDED");
        assertThat(slept.get()).isEqualTo(2000);
    }

    @Test
    void invalidConfigurationIsRejected() {
        try (var validator = Validation.buildDefaultValidatorFactory()) {
            assertThat(validator.getValidator().validate(
                    new SimulationProperties(-1, new BigDecimal("1.1"), false))).hasSize(2);
        }
    }
}
