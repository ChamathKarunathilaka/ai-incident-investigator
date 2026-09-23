package com.aiincidentinvestigator.simulation.payment;

import io.micrometer.core.instrument.MeterRegistry;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"events.enabled=false", "inventory.initial-stock=10"})
@AutoConfigureMockMvc
@AutoConfigureObservability
class MonitoringApiTest {
    @Autowired MockMvc mvc;
    @Autowired MeterRegistry registry;

    private double count(String name, String... tags) {
        return registry.get(name).tags(tags).counter().count();
    }

    @Test
    void exposesScrapeAndHealthButNotSensitiveActuatorEndpoints() throws Exception {
        mvc.perform(get("/actuator/health")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("UP"));
        String scrape = mvc.perform(get("/actuator/prometheus").header("X-Correlation-ID", "metrics-scrape-123"))
                .andExpect(status().isOk()).andExpect(header().string("X-Correlation-ID", "metrics-scrape-123"))
                .andReturn().getResponse().getContentAsString();
        assertThat(scrape).contains("# HELP", "jvm_memory_used_bytes", "process_uptime_seconds",
                "service=\"payment-service\"").doesNotContain("correlationId=", "entityId=", "metrics-scrape-123");
        mvc.perform(get("/actuator/env")).andExpect(status().isNotFound());
        mvc.perform(get("/actuator/metrics")).andExpect(status().isNotFound());
    }

    @org.springframework.test.context.bean.override.mockito.MockitoBean
    SimulationPolicy simulation;

    @Test
    void successfulAndFailedPaymentsIncrementOutcomesAndTimers() throws Exception {
        org.mockito.Mockito.when(simulation.shouldFail()).thenReturn(false, true);
        double attempts = count("simulation.payments.attempts");
        double succeeded = count("simulation.payments.outcomes", "outcome", "succeeded");
        double failed = count("simulation.payments.outcomes", "outcome", "failed");
        long timed = registry.get("simulation.payments.processing").tag("outcome", "failed").timer().count();
        mvc.perform(post("/api/payments").contentType("application/json").content(PaymentApiTest.request("10.00")))
                .andExpect(status().isCreated());
        mvc.perform(post("/api/payments").contentType("application/json").content(PaymentApiTest.request("10.00")))
                .andExpect(status().isUnprocessableEntity());
        assertThat(count("simulation.payments.attempts") - attempts).isEqualTo(2);
        assertThat(count("simulation.payments.outcomes", "outcome", "succeeded") - succeeded).isEqualTo(1);
        assertThat(count("simulation.payments.outcomes", "outcome", "failed") - failed).isEqualTo(1);
        assertThat(registry.get("simulation.payments.processing").tag("outcome", "failed").timer().count() - timed).isEqualTo(1);
    }

    @Test
    void invalidPaymentDoesNotIncrementAttempts() throws Exception {
        double attempts = count("simulation.payments.attempts");
        mvc.perform(post("/api/payments").contentType("application/json").content(PaymentApiTest.request("-1")))
                .andExpect(status().isBadRequest());
        assertThat(count("simulation.payments.attempts")).isEqualTo(attempts);
    }
}
