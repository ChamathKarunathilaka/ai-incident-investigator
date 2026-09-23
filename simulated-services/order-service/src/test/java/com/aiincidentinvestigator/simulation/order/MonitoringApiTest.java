package com.aiincidentinvestigator.simulation.order;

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
        assertThat(scrape).contains("simulation_orders_creations_total", "# HELP", "jvm_memory_used_bytes", "process_uptime_seconds",
                "service=\"order-service\"").doesNotContain("correlationId=", "entityId=", "metrics-scrape-123");
        mvc.perform(get("/actuator/env")).andExpect(status().isNotFound());
        mvc.perform(get("/actuator/metrics")).andExpect(status().isNotFound());
    }

    @org.springframework.test.context.bean.override.mockito.MockitoBean
    DownstreamGateway gateway;

    private String request() {
        return "{\"userId\":\"" + java.util.UUID.randomUUID() + "\",\"productId\":\"SKU-001\",\"quantity\":2,\"amount\":10}";
    }

    @Test
    void successAndBusinessRejectionIncrementDifferentOutcomes() throws Exception {
        org.mockito.Mockito.when(gateway.pay(org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.any(),
                org.mockito.ArgumentMatchers.any())).thenReturn(java.util.UUID.randomUUID());
        double created = count("simulation.orders.creations");
        double completed = count("simulation.orders.outcomes", "outcome", "completed");
        double rejected = count("simulation.orders.outcomes", "outcome", "rejected");
        mvc.perform(post("/api/orders").contentType("application/json").content(request()))
                .andExpect(status().isCreated());
        org.mockito.Mockito.doThrow(new DownstreamFailure(DownstreamFailure.Kind.REJECTED, 409, null))
                .when(gateway).reserve(org.mockito.ArgumentMatchers.anyString(),
                        org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.anyInt());
        mvc.perform(post("/api/orders").contentType("application/json").content(request()))
                .andExpect(status().isConflict());
        assertThat(count("simulation.orders.creations") - created).isEqualTo(2);
        assertThat(count("simulation.orders.outcomes", "outcome", "completed") - completed).isEqualTo(1);
        assertThat(count("simulation.orders.outcomes", "outcome", "rejected") - rejected).isEqualTo(1);
    }

    @Test
    void timeoutCountsReviewRequiredInsteadOfDefiniteRejection() throws Exception {
        double review = count("simulation.orders.outcomes", "outcome", "review_required");
        double rejected = count("simulation.orders.outcomes", "outcome", "rejected");
        long timed = registry.get("simulation.orders.processing").tag("outcome", "review_required").timer().count();
        org.mockito.Mockito.when(gateway.pay(org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.any(),
                org.mockito.ArgumentMatchers.any()))
                .thenThrow(new DownstreamFailure(DownstreamFailure.Kind.TIMEOUT, 0, null));
        mvc.perform(post("/api/orders").contentType("application/json").content(request()))
                .andExpect(status().isGatewayTimeout()).andExpect(jsonPath("$.status").value("REVIEW_REQUIRED"));
        assertThat(count("simulation.orders.outcomes", "outcome", "review_required") - review).isEqualTo(1);
        assertThat(count("simulation.orders.outcomes", "outcome", "rejected")).isEqualTo(rejected);
        assertThat(registry.get("simulation.orders.processing").tag("outcome", "review_required").timer().count() - timed).isEqualTo(1);
    }
}
