package com.aiincidentinvestigator.simulation.payment;

import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import com.aiincidentinvestigator.simulation.payment.events.DomainEvent;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"simulation.force-failure=false", "simulation.failure-rate=0", "simulation.latency-ms=0", "events.enabled=true"})
@AutoConfigureMockMvc
class EventHttpTest {
    @Autowired MockMvc mvc;
    @MockitoBean KafkaTemplate<String, DomainEvent> kafka;

    @Test
    void httpCorrelationReachesRealPublisherEnvelopeEvenWhenKafkaFails() throws Exception {
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class)))
                .thenReturn(CompletableFuture.failedFuture(new IllegalStateException("offline")));
        String orderId = UUID.randomUUID().toString();
        mvc.perform(post("/api/payments").contentType("application/json")
                .header("X-Correlation-ID", "http-event-123")
                .content("{\"orderId\":\"" + orderId + "\",\"userId\":\"" + UUID.randomUUID()
                        + "\",\"amount\":10.00}"))
                .andExpect(status().isCreated()).andExpect(header().string("X-Correlation-ID", "http-event-123"));
        var captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(kafka, timeout(3000)).send(eq("incident-events"), eq("http-event-123"), captor.capture());
        DomainEvent event = captor.getValue();
        assertThat(event.eventType()).isEqualTo("PaymentProcessed");
        assertThat(event.correlationId()).isEqualTo("http-event-123");
        assertThat(event.eventId()).isNotNull();
        assertThat(event.timestamp()).isNotNull();
        assertThat(event.serviceName()).isEqualTo("payment-service");
        assertThat(event.entityId()).isNotBlank();
        assertThat(event.data().get("orderId").toString()).isEqualTo(orderId);
    }

    @Test
    void generatedHttpCorrelationAlsoReachesEvent() throws Exception {
        when(kafka.send(anyString(), anyString(), any(DomainEvent.class)))
                .thenReturn(new CompletableFuture<>());
        String correlation = mvc.perform(post("/api/payments").contentType("application/json")
                .content(PaymentApiTest.request("12.00"))).andExpect(status().isCreated())
                .andReturn().getResponse().getHeader("X-Correlation-ID");
        var captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(kafka, timeout(3000)).send(eq("incident-events"), eq(correlation), captor.capture());
        assertThat(captor.getValue().correlationId()).isEqualTo(correlation);
    }
}
