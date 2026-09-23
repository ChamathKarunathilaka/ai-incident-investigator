package com.aiincidentinvestigator.simulation.inventory;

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
                "service=\"inventory-service\"").doesNotContain("correlationId=", "entityId=", "metrics-scrape-123");
        mvc.perform(get("/actuator/env")).andExpect(status().isNotFound());
        mvc.perform(get("/actuator/metrics")).andExpect(status().isNotFound());
    }

    @Test
    void reservationsFailuresAndRollbackCountActualTransitions() throws Exception {
        double attempts = count("simulation.inventory.reservation.attempts");
        double successes = count("simulation.inventory.reservation.successes");
        double reuses = count("simulation.inventory.reservation.reuses");
        double failures = count("simulation.inventory.reservation.failures", "reason", "INSUFFICIENT_INVENTORY");
        double releases = count("simulation.inventory.releases");
        String id = java.util.UUID.randomUUID().toString();
        String body = "{\"reservationId\":\"" + id + "\",\"quantity\":2}";
        for (int i = 0; i < 2; i++) {
            mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json").content(body))
                    .andExpect(status().isOk());
        }
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json")
                .content("{\"reservationId\":\"" + java.util.UUID.randomUUID() + "\",\"quantity\":100}"))
                .andExpect(status().isConflict());
        for (int i = 0; i < 2; i++) {
            mvc.perform(post("/api/inventory/SKU-001/release").contentType("application/json")
                    .content("{\"reservationId\":\"" + id + "\"}")).andExpect(status().isOk());
        }
        assertThat(count("simulation.inventory.reservation.attempts") - attempts).isEqualTo(3);
        assertThat(count("simulation.inventory.reservation.successes") - successes).isEqualTo(1);
        assertThat(count("simulation.inventory.reservation.reuses") - reuses).isEqualTo(1);
        assertThat(count("simulation.inventory.reservation.failures", "reason", "INSUFFICIENT_INVENTORY") - failures).isEqualTo(1);
        assertThat(count("simulation.inventory.releases") - releases).isEqualTo(1);
    }

    @Test
    void invalidInputDoesNotCountAsBusinessAttemptButMissingProductDoes() throws Exception {
        double attempts = count("simulation.inventory.reservation.attempts");
        double failures = count("simulation.inventory.reservation.failures", "reason", "PRODUCT_NOT_FOUND");
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
        assertThat(count("simulation.inventory.reservation.attempts")).isEqualTo(attempts);
        mvc.perform(post("/api/inventory/missing/reserve").contentType("application/json")
                .content("{\"reservationId\":\"" + java.util.UUID.randomUUID() + "\",\"quantity\":1}"))
                .andExpect(status().isNotFound());
        assertThat(count("simulation.inventory.reservation.attempts") - attempts).isEqualTo(1);
        assertThat(count("simulation.inventory.reservation.failures", "reason", "PRODUCT_NOT_FOUND") - failures).isEqualTo(1);
    }
}
