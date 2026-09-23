package com.aiincidentinvestigator.simulation.user;

import java.util.UUID;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
class UserApiTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    void createsListsAndLooksUpUserWithCorrelation() throws Exception {
        String content = mvc.perform(post("/api/users").contentType("application/json")
                .header("X-Correlation-ID", "user-test-123")
                .content("{\"name\":\"Ada\",\"email\":\"ada@example.test\"}"))
                .andExpect(status().isCreated()).andExpect(header().string("X-Correlation-ID", "user-test-123"))
                .andExpect(jsonPath("$.name").value("Ada")).andReturn().getResponse().getContentAsString();
        String id = json.readTree(content).get("id").asText();
        mvc.perform(get("/api/users/" + id)).andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("ada@example.test"));
        mvc.perform(get("/api/users")).andExpect(status().isOk()).andExpect(jsonPath("$").isArray());
        assertThat(MDC.get("correlationId")).isNull();
    }

    @Test
    void returnsSafeNotFoundWithGeneratedCorrelation() throws Exception {
        mvc.perform(get("/api/users/" + UUID.randomUUID())).andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("USER_NOT_FOUND"))
                .andExpect(jsonPath("$.correlationId").isNotEmpty())
                .andExpect(header().exists("X-Correlation-ID"));
    }

    @Test
    void rejectsInvalidAndMalformedRequests() throws Exception {
        mvc.perform(post("/api/users").contentType("application/json")
                .content("{\"name\":\" \",\"email\":\"bad\"}")).andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
        mvc.perform(post("/api/users").contentType("application/json").content("{"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/users/not-a-uuid")).andExpect(status().isBadRequest());
    }

    @Test
    void replacesUnsafeCorrelationAndKeepsMetricsInspectionPrivate() throws Exception {
        mvc.perform(get("/actuator/health").header("X-Correlation-ID", "unsafe id"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("UP"))
                .andExpect(header().string("X-Correlation-ID", org.hamcrest.Matchers.not("unsafe id")));
        mvc.perform(get("/actuator/metrics")).andExpect(status().isNotFound());
    }
}
