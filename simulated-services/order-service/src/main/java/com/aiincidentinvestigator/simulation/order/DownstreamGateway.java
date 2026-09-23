package com.aiincidentinvestigator.simulation.order;

import java.math.BigDecimal;
import java.net.SocketTimeoutException;
import java.util.UUID;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;

@Component
public class DownstreamGateway {
    private static final Logger log = LoggerFactory.getLogger(DownstreamGateway.class);
    private final RestClient client;
    private final DownstreamProperties properties;

    public record ReserveRequest(UUID reservationId, int quantity) {}
    public record ReleaseRequest(UUID reservationId) {}
    public record Reservation(UUID reservationId, String productId, int quantity,
                              String status, int availableQuantity) {}
    public record PaymentRequest(UUID orderId, UUID userId, BigDecimal amount) {}
    public record Payment(UUID id, UUID orderId, UUID userId, BigDecimal amount, String status) {}

    private final OrderMetrics metrics;

    public DownstreamGateway(RestClient client, DownstreamProperties properties, OrderMetrics metrics) {
        this.metrics = metrics;
        this.client = client;
        this.properties = properties;
    }

    public void reserve(String productId, UUID reservationId, int quantity) {
        invoke("RESERVE_INVENTORY", reservationId, () -> {
            var result = client.post().uri(properties.inventoryUrl() + "/api/inventory/{id}/reserve", productId)
                    .contentType(MediaType.APPLICATION_JSON).body(new ReserveRequest(reservationId, quantity))
                    .retrieve().body(Reservation.class);
            if (result == null || !reservationId.equals(result.reservationId())
                    || !productId.equals(result.productId()) || result.quantity() != quantity
                    || !"RESERVED".equals(result.status())) {
                throw new RestClientException("Invalid inventory reservation response");
            }
            return result;
        });
    }

    public void release(String productId, UUID reservationId) {
        invoke("RELEASE_INVENTORY", reservationId, () -> {
            var result = client.post().uri(properties.inventoryUrl() + "/api/inventory/{id}/release", productId)
                    .contentType(MediaType.APPLICATION_JSON).body(new ReleaseRequest(reservationId))
                    .retrieve().body(Reservation.class);
            if (result == null || !reservationId.equals(result.reservationId())
                    || !productId.equals(result.productId()) || !"RELEASED".equals(result.status())) {
                throw new RestClientException("Invalid inventory release response");
            }
            return result;
        });
    }

    public UUID pay(UUID orderId, UUID userId, BigDecimal amount) {
        return invoke("PROCESS_PAYMENT", orderId, () -> {
            var result = client.post().uri(properties.paymentUrl() + "/api/payments")
                    .contentType(MediaType.APPLICATION_JSON).body(new PaymentRequest(orderId, userId, amount))
                    .retrieve().body(Payment.class);
            if (result == null || result.id() == null || !orderId.equals(result.orderId())
                    || !userId.equals(result.userId()) || result.amount() == null
                    || amount.compareTo(result.amount()) != 0 || !"SUCCEEDED".equals(result.status())) {
                throw new RestClientException("Invalid payment response");
            }
            return result.id();
        });
    }

    private <T> T invoke(String operation, UUID orderId, Supplier<T> call) {
        long start = System.nanoTime();
        try {
            T result = call.get();
            log.atInfo().addKeyValue("operation", operation).addKeyValue("orderId", orderId)
                    .addKeyValue("durationMs", (System.nanoTime() - start) / 1_000_000)
                    .log("Downstream call succeeded");
            return result;
        } catch (RestClientException exception) {
            int status = exception instanceof RestClientResponseException response
                    ? response.getStatusCode().value() : 0;
            boolean businessRejection = operation.equals("PROCESS_PAYMENT")
                    ? status == 422 : status == 404 || status == 409;
            var kind = businessRejection ? DownstreamFailure.Kind.REJECTED
                    : isTimeout(exception) ? DownstreamFailure.Kind.TIMEOUT : DownstreamFailure.Kind.UNAVAILABLE;
            log.atWarn().addKeyValue("operation", operation).addKeyValue("orderId", orderId)
                    .addKeyValue("downstreamStatus", status).addKeyValue("errorCode", kind)
                    .addKeyValue("durationMs", (System.nanoTime() - start) / 1_000_000)
                    .setCause(exception).log("Downstream call failed");
            metrics.downstreamFailed(operation, kind);
            throw new DownstreamFailure(kind, status, exception);
        }
    }

    private boolean isTimeout(Throwable exception) {
        for (Throwable cause = exception; cause != null; cause = cause.getCause()) {
            if (cause instanceof SocketTimeoutException) return true;
        }
        return false;
    }
}
