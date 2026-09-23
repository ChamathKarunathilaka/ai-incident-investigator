package com.aiincidentinvestigator.simulation.inventory;

import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.web.servlet.MockMvc;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = "inventory.initial-stock=2")
@AutoConfigureMockMvc
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_EACH_TEST_METHOD)
class InventoryApiTest {
    @org.springframework.test.context.bean.override.mockito.MockitoBean
    com.aiincidentinvestigator.simulation.inventory.events.EventPublisher events;
    @Autowired MockMvc mvc;

    @Test
    void reservesExhaustsAndReleasesExactlyOnce() throws Exception {
        String id = UUID.randomUUID().toString();
        String body = "{\"reservationId\":\"" + id + "\",\"quantity\":2}";
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json").content(body))
                .andExpect(status().isOk()).andExpect(jsonPath("$.availableQuantity").value(0));
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json").content(body))
                .andExpect(status().isOk()).andExpect(jsonPath("$.availableQuantity").value(0));
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json")
                .content("{\"reservationId\":\"" + UUID.randomUUID() + "\",\"quantity\":1}"))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("INSUFFICIENT_INVENTORY"));
        for (int i = 0; i < 2; i++) {
            mvc.perform(post("/api/inventory/SKU-001/release").contentType("application/json")
                    .content("{\"reservationId\":\"" + id + "\"}")).andExpect(status().isOk())
                    .andExpect(jsonPath("$.availableQuantity").value(2))
                    .andExpect(jsonPath("$.status").value("RELEASED"));
        }
        mvc.perform(get("/api/inventory/SKU-001")).andExpect(status().isOk())
                .andExpect(jsonPath("$.availableQuantity").value(2));
    }

    @Test
    void rejectsUnknownProductInvalidQuantityAndUnknownRelease() throws Exception {
        mvc.perform(get("/api/inventory/missing")).andExpect(status().isNotFound());
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json")
                .content("{\"reservationId\":\"" + UUID.randomUUID() + "\",\"quantity\":1.5}"))
                .andExpect(status().isBadRequest());
        mvc.perform(post("/api/inventory/SKU-001/reserve").contentType("application/json")
                .content("{\"reservationId\":\"" + UUID.randomUUID() + "\",\"quantity\":0}"))
                .andExpect(status().isBadRequest());
        mvc.perform(post("/api/inventory/SKU-001/release").contentType("application/json")
                .content("{\"reservationId\":\"" + UUID.randomUUID() + "\"}"))
                .andExpect(status().isNotFound());
    }
}
