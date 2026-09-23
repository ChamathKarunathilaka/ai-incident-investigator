package com.aiincidentinvestigator.simulation.order;

import java.net.SocketTimeoutException;
import java.util.UUID;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.mock.http.client.MockClientHttpRequest;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.web.client.RestClient;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import org.springframework.test.web.client.match.MockRestRequestMatchers;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"downstream.inventory-url=http://inventory.test",
        "downstream.payment-url=http://payment.test"})
@AutoConfigureMockMvc
@Import(OrderApiTest.ClientConfig.class)
class OrderApiTest {
    @org.springframework.test.context.bean.override.mockito.MockitoBean
    com.aiincidentinvestigator.simulation.order.events.EventPublisher events;
    private static final String CORRELATION = "order-test-correlation";
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired MockRestServiceServer downstream;

    @TestConfiguration
    static class ClientConfig {
        @Bean
        RestClient.Builder mockBuilder(DownstreamProperties properties) {
            return new HttpConfiguration().downstreamClient(properties).mutate();
        }

        @Bean
        MockRestServiceServer mockServer(@Qualifier("mockBuilder") RestClient.Builder builder) {
            return MockRestServiceServer.bindTo(builder).build();
        }

        @Bean
        @Primary
        RestClient mockClient(@Qualifier("mockBuilder") RestClient.Builder builder, MockRestServiceServer server) {
            return builder.build();
        }
    }

    @BeforeEach
    void reset() { downstream.reset(); }

    private String request() {
        return "{\"userId\":\"" + UUID.randomUUID()
                + "\",\"productId\":\"SKU-001\",\"quantity\":2,\"amount\":25.00}";
    }

    private void reserve() {
        downstream.expect(requestTo("http://inventory.test/api/inventory/SKU-001/reserve"))
                .andExpect(method(org.springframework.http.HttpMethod.POST))
                .andExpect(MockRestRequestMatchers.header("X-Correlation-ID", CORRELATION))
                .andRespond(request -> {
                    var body = json.readTree(((MockClientHttpRequest) request).getBodyAsString());
                    assertThat(body.get("quantity").asInt()).isEqualTo(2);
                    return withSuccess("{\"reservationId\":\"" + body.get("reservationId").asText()
                            + "\",\"productId\":\"SKU-001\",\"quantity\":2,\"status\":\"RESERVED\",\"availableQuantity\":8}",
                            MediaType.APPLICATION_JSON).createResponse(request);
                });
    }

    private void release() {
        downstream.expect(requestTo("http://inventory.test/api/inventory/SKU-001/release"))
                .andExpect(MockRestRequestMatchers.header("X-Correlation-ID", CORRELATION))
                .andRespond(request -> {
                    var body = json.readTree(((MockClientHttpRequest) request).getBodyAsString());
                    return withSuccess("{\"reservationId\":\"" + body.get("reservationId").asText()
                            + "\",\"productId\":\"SKU-001\",\"quantity\":2,\"status\":\"RELEASED\",\"availableQuantity\":10}",
                            MediaType.APPLICATION_JSON).createResponse(request);
                });
    }

    @Test
    void completesOrderAndPropagatesCorrelationAcrossRealClientCode() throws Exception {
        reserve();
        UUID paymentId = UUID.randomUUID();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andExpect(MockRestRequestMatchers.header("X-Correlation-ID", CORRELATION))
                .andRespond(request -> {
                    var body = json.readTree(((MockClientHttpRequest) request).getBodyAsString());
                    return withSuccess("{\"id\":\"" + paymentId + "\",\"orderId\":\""
                            + body.get("orderId").asText() + "\",\"userId\":\"" + body.get("userId").asText()
                            + "\",\"amount\":25.00,\"status\":\"SUCCEEDED\"}",
                            MediaType.APPLICATION_JSON).createResponse(request);
                });
        String body = mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isCreated())
                .andExpect(header().string("X-Correlation-ID", CORRELATION))
                .andExpect(jsonPath("$.status").value("COMPLETED"))
                .andExpect(jsonPath("$.paymentId").value(paymentId.toString()))
                .andReturn().getResponse().getContentAsString();
        mvc.perform(get("/api/orders/" + json.readTree(body).get("id").asText()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("COMPLETED"));
        downstream.verify();
    }

    @Test
    void inventoryFailureRejectsWithoutCallingPayment() throws Exception {
        downstream.expect(requestTo("http://inventory.test/api/inventory/SKU-001/reserve"))
                .andRespond(withStatus(HttpStatus.CONFLICT));
        mvc.perform(post("/api/orders").contentType("application/json").content(request()))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.status").value("REJECTED"))
                .andExpect(jsonPath("$.inventoryStatus").value("NOT_RESERVED"));
        downstream.verify();
    }

    @Test
    void paymentRejectionReleasesInventoryAndPersistsRejectedOrder() throws Exception {
        reserve();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andRespond(withStatus(HttpStatus.UNPROCESSABLE_ENTITY));
        release();
        String body = mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.status").value("REJECTED"))
                .andExpect(jsonPath("$.failureCode").value("PAYMENT_REJECTED"))
                .andExpect(jsonPath("$.inventoryStatus").value("RELEASED"))
                .andReturn().getResponse().getContentAsString();
        mvc.perform(get("/api/orders/" + json.readTree(body).get("id").asText()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("REJECTED"));
        downstream.verify();
    }

    @Test
    void paymentTimeoutReleasesInventoryButDoesNotPretendPaymentFailed() throws Exception {
        reserve();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andRespond(withException(new SocketTimeoutException("private internal details")));
        release();
        mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isGatewayTimeout())
                .andExpect(jsonPath("$.status").value("REVIEW_REQUIRED"))
                .andExpect(jsonPath("$.failureCode").value("PAYMENT_UNCERTAIN"))
                .andExpect(jsonPath("$.inventoryStatus").value("RELEASED"))
                .andExpect(content().string(org.hamcrest.Matchers.not(
                        org.hamcrest.Matchers.containsString("private internal details"))));
        downstream.verify();
    }

    @Test
    void downstreamServerErrorIsSanitizedAndCompensated() throws Exception {
        reserve();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andRespond(withServerError().body("secret exception stack trace"));
        release();
        mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.failureCode").value("PAYMENT_UNCERTAIN"));
        downstream.verify();
    }

    @Test
    void rollbackFailureIsVisibleInsteadOfClaimingStockWasRestored() throws Exception {
        reserve();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andRespond(withStatus(HttpStatus.UNPROCESSABLE_ENTITY));
        downstream.expect(requestTo("http://inventory.test/api/inventory/SKU-001/release"))
                .andRespond(withServerError());
        mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.status").value("REVIEW_REQUIRED"))
                .andExpect(jsonPath("$.failureCode").value("INVENTORY_RELEASE_FAILED"))
                .andExpect(jsonPath("$.inventoryStatus").value("RELEASE_FAILED"));
        downstream.verify();
    }

    @Test
    void uncertainInventoryOutcomeStopsBeforePayment() throws Exception {
        downstream.expect(requestTo("http://inventory.test/api/inventory/SKU-001/reserve"))
                .andRespond(withException(new SocketTimeoutException()));
        mvc.perform(post("/api/orders").contentType("application/json").content(request()))
                .andExpect(status().isGatewayTimeout())
                .andExpect(jsonPath("$.failureCode").value("INVENTORY_UNCERTAIN"))
                .andExpect(jsonPath("$.inventoryStatus").value("UNKNOWN"));
        downstream.verify();
    }

    @Test
    void malformedDownstreamSuccessDoesNotCompleteOrder() throws Exception {
        reserve();
        downstream.expect(requestTo("http://payment.test/api/payments"))
                .andRespond(withSuccess("{}", MediaType.APPLICATION_JSON));
        release();
        mvc.perform(post("/api/orders").header("X-Correlation-ID", CORRELATION)
                .contentType("application/json").content(request())).andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.status").value("REVIEW_REQUIRED"));
        downstream.verify();
    }

    @Test
    void rejectsInvalidOrderBeforeDownstreamCallsAndHandlesMissingId() throws Exception {
        mvc.perform(post("/api/orders").contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/orders/" + UUID.randomUUID())).andExpect(status().isNotFound());
        mvc.perform(post("/api/orders").contentType("application/json")
                .content(request().replace("\"quantity\":2", "\"quantity\":1.5")))
                .andExpect(status().isBadRequest());
        downstream.verify();
    }
}
