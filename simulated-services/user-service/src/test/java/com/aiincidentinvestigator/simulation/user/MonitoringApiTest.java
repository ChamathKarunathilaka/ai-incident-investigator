package com.aiincidentinvestigator.simulation.user;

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
        assertThat(scrape).contains("simulation_users_creations_total", "# HELP", "jvm_memory_used_bytes", "process_uptime_seconds",
                "service=\"user-service\"").doesNotContain("correlationId=", "entityId=", "metrics-scrape-123");
        mvc.perform(get("/actuator/env")).andExpect(status().isNotFound());
        mvc.perform(get("/actuator/metrics")).andExpect(status().isNotFound());
    }

    @Test
    void userRequestsAndCreationsHaveDifferentSemantics() throws Exception {
        double created = count("simulation.users.creations");
        double requests = count("simulation.users.requests", "method", "POST");
        mvc.perform(post("/api/users").contentType("application/json")
                .header("X-Correlation-ID", "metrics-user-123")
                .content("{\"name\":\"Metrics\",\"email\":\"metrics@example.test\"}"))
                .andExpect(status().isCreated())
                .andExpect(header().string("X-Correlation-ID", "metrics-user-123"));
        mvc.perform(post("/api/users").contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
        assertThat(count("simulation.users.creations") - created).isEqualTo(1);
        assertThat(count("simulation.users.requests", "method", "POST") - requests).isEqualTo(2);
    }

    @Test
    void lookupErrorsAreCountedByHttpStatusWithoutEntityLabels() throws Exception {
        String id = java.util.UUID.randomUUID().toString();
        mvc.perform(get("/api/users/" + id)).andExpect(status().isNotFound());
        String scrape = mvc.perform(get("/actuator/prometheus")).andReturn().getResponse().getContentAsString();
        assertThat(scrape).contains("http_server_requests_seconds_count", "status=\"404\"")
                .doesNotContain(id, "correlationId=", "userId=");
    }
}
