package com.aiincidentinvestigator.simulation.payment;

import java.util.UUID;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"simulation.latency-ms=0", "simulation.failure-rate=0", "simulation.force-failure=false"})
@AutoConfigureMockMvc
class PaymentApiTest {
    @org.springframework.test.context.bean.override.mockito.MockitoBean
    com.aiincidentinvestigator.simulation.payment.events.EventPublisher events;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    static String request(String amount) {
        return "{\"orderId\":\"" + UUID.randomUUID() + "\",\"userId\":\"" + UUID.randomUUID()
                + "\",\"amount\":" + amount + "}";
    }

    @Test
    void succeedsAndCanBeLookedUp() throws Exception {
        String body = mvc.perform(post("/api/payments").contentType("application/json").content(request("12.50")))
                .andExpect(status().isCreated()).andExpect(jsonPath("$.status").value("SUCCEEDED"))
                .andReturn().getResponse().getContentAsString();
        mvc.perform(get("/api/payments/" + json.readTree(body).get("id").asText()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.amount").value(12.5));
    }

    @Test
    void rejectsInvalidPaymentAndUnknownId() throws Exception {
        mvc.perform(post("/api/payments").contentType("application/json").content(request("-1")))
                .andExpect(status().isBadRequest());
        mvc.perform(post("/api/payments").contentType("application/json").content(request("1.234")))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/payments/" + UUID.randomUUID())).andExpect(status().isNotFound());
    }
}
