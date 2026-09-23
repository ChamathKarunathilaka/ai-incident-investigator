package com.aiincidentinvestigator.simulation.order;

import java.net.SocketTimeoutException;
import java.util.UUID;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

class DownstreamMetricsTest {
    @Test
    void recordsBoundedFailureReasonsAtTheHttpClientBoundary() {
        var registry = new SimpleMeterRegistry();
        try {
            var builder = RestClient.builder();
            var server = MockRestServiceServer.bindTo(builder).build();
            var gateway = new DownstreamGateway(builder.build(),
                    new DownstreamProperties("http://inventory.test", "http://payment.test", 100, 100),
                    new OrderMetrics(registry));
            server.expect(requestTo("http://inventory.test/api/inventory/SKU-001/reserve"))
                    .andRespond(withStatus(HttpStatus.CONFLICT));
            server.expect(requestTo("http://inventory.test/api/inventory/SKU-001/release"))
                    .andRespond(withException(new SocketTimeoutException()));
            assertThatThrownBy(() -> gateway.reserve("SKU-001", UUID.randomUUID(), 1)).isInstanceOf(DownstreamFailure.class);
            assertThatThrownBy(() -> gateway.release("SKU-001", UUID.randomUUID())).isInstanceOf(DownstreamFailure.class);
            assertThat(registry.get("simulation.orders.downstream.failures")
                    .tags("operation", "RESERVE_INVENTORY", "reason", "REJECTED").counter().count()).isEqualTo(1);
            assertThat(registry.get("simulation.orders.downstream.failures")
                    .tags("operation", "RELEASE_INVENTORY", "reason", "TIMEOUT").counter().count()).isEqualTo(1);
            server.verify();
        } finally {
            registry.close();
        }
    }

    @Test
    void recordsUnexpectedOrderErrorsAndDuration() {
        var registry = new SimpleMeterRegistry();
        try {
            var gateway = org.mockito.Mockito.mock(DownstreamGateway.class);
            org.mockito.Mockito.doThrow(new IllegalStateException("unexpected"))
                    .when(gateway).reserve(org.mockito.ArgumentMatchers.anyString(),
                            org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.anyInt());
            var workflow = new OrderWorkflow(gateway,
                    org.mockito.Mockito.mock(com.aiincidentinvestigator.simulation.order.events.EventPublisher.class),
                    new OrderMetrics(registry));
            assertThatThrownBy(() -> workflow.create(new OrderController.CreateOrder(UUID.randomUUID(),
                    "SKU-001", 1, java.math.BigDecimal.TEN))).isInstanceOf(IllegalStateException.class);
            assertThat(registry.get("simulation.orders.outcomes").tag("outcome", "error").counter().count()).isEqualTo(1);
            assertThat(registry.get("simulation.orders.processing").tag("outcome", "error").timer().count()).isEqualTo(1);
        } finally {
            registry.close();
        }
    }
}
