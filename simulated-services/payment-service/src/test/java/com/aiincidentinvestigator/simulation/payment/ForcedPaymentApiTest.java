package com.aiincidentinvestigator.simulation.payment;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"simulation.force-failure=true", "simulation.failure-rate=0", "simulation.latency-ms=0"})
@AutoConfigureMockMvc
class ForcedPaymentApiTest {
    @org.springframework.test.context.bean.override.mockito.MockitoBean
    com.aiincidentinvestigator.simulation.payment.events.EventPublisher events;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    void forcedFailureIsStoredAndReturns422() throws Exception {
        String body = mvc.perform(post("/api/payments").contentType("application/json")
                .content(PaymentApiTest.request("10.00"))).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.status").value("FAILED")).andReturn().getResponse().getContentAsString();
        mvc.perform(get("/api/payments/" + json.readTree(body).get("id").asText()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("FAILED"));
    }
}
