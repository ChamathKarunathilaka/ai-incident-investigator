package com.aiincidentinvestigator.simulation.order;

import java.util.UUID;
import java.util.Map;
import java.util.LinkedHashMap;
import com.aiincidentinvestigator.simulation.order.events.EventPublisher;
import java.util.concurrent.ConcurrentHashMap;
import com.aiincidentinvestigator.simulation.order.web.ApiException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

@Service
public class OrderWorkflow {
    private static final Logger log = LoggerFactory.getLogger(OrderWorkflow.class);
    private final ConcurrentHashMap<UUID, OrderController.Order> orders = new ConcurrentHashMap<>();
    private final DownstreamGateway gateway;

    private final EventPublisher events;

    private final OrderMetrics metrics;

    public OrderWorkflow(DownstreamGateway gateway, EventPublisher events, OrderMetrics metrics) {
        this.metrics = metrics;
        this.gateway = gateway;
        this.events = events;
    }

    public OrderController.Outcome create(OrderController.CreateOrder request) {
        var sample = metrics.started();
        String outcome = "error";
        try {
            var result = createOrder(request);
            outcome = result.order().status().toLowerCase(java.util.Locale.ROOT);
            return result;
        } finally {
            metrics.finished(sample, outcome);
        }
    }

    private OrderController.Outcome createOrder(OrderController.CreateOrder request) {
        UUID id = UUID.randomUUID();
        long start = System.nanoTime();
        log.atInfo().addKeyValue("operation", "CREATE_ORDER").addKeyValue("orderId", id)
                .addKeyValue("userId", request.userId()).addKeyValue("productId", request.productId())
                .log("Order started");
        events.publish("OrderCreated", id.toString(), Map.of("userId", request.userId(),
                "productId", request.productId(), "quantity", request.quantity(), "amount", request.amount()));
        try {
            gateway.reserve(request.productId(), id, request.quantity());
        } catch (DownstreamFailure failure) {
            if (failure.kind() == DownstreamFailure.Kind.REJECTED) {
                int status = failure.downstreamStatus() == 409 ? 409 : 422;
                return finish(request, id, status, "REJECTED", "INVENTORY_REJECTED",
                        null, "NOT_RESERVED", start);
            }
            // A lost response cannot prove whether the downstream mutation happened.
            return finish(request, id, failure.kind() == DownstreamFailure.Kind.TIMEOUT ? 504 : 502,
                    "REVIEW_REQUIRED", "INVENTORY_UNCERTAIN", null, "UNKNOWN", start);
        }

        UUID paymentId;
        try {
            paymentId = gateway.pay(id, request.userId(), request.amount());
        } catch (DownstreamFailure failure) {
            boolean released = release(request.productId(), id);
            if (!released) {
                return finish(request, id, 502, "REVIEW_REQUIRED", "INVENTORY_RELEASE_FAILED",
                        null, "RELEASE_FAILED", start);
            }
            if (failure.kind() == DownstreamFailure.Kind.REJECTED) {
                return finish(request, id, 422, "REJECTED", "PAYMENT_REJECTED", null, "RELEASED", start);
            }
            return finish(request, id, failure.kind() == DownstreamFailure.Kind.TIMEOUT ? 504 : 502,
                    "REVIEW_REQUIRED", "PAYMENT_UNCERTAIN", null, "RELEASED", start);
        }
        return finish(request, id, 201, "COMPLETED", null, paymentId, "RESERVED", start);
    }

    public OrderController.Order get(UUID id) {
        var order = orders.get(id);
        if (order == null) {
            log.atWarn().addKeyValue("operation", "LOOKUP_ORDER").addKeyValue("orderId", id)
                    .log("Order not found");
            throw new ApiException(HttpStatus.NOT_FOUND, "ORDER_NOT_FOUND", "Order not found");
        }
        log.atInfo().addKeyValue("operation", "LOOKUP_ORDER").addKeyValue("orderId", id)
                .log("Order found");
        return order;
    }

    private boolean release(String productId, UUID id) {
        try {
            gateway.release(productId, id);
            return true;
        } catch (DownstreamFailure failure) {
            log.atError().addKeyValue("operation", "COMPENSATE_ORDER").addKeyValue("orderId", id)
                    .addKeyValue("productId", productId).setCause(failure)
                    .log("Inventory release failed; manual review required");
            return false;
        }
    }

    private OrderController.Outcome finish(OrderController.CreateOrder request, UUID id, int httpStatus,
            String status, String code, UUID paymentId, String inventoryStatus, long start) {
        var order = new OrderController.Order(id, request.userId(), request.productId(), request.quantity(),
                request.amount(), status, code, paymentId, inventoryStatus);
        orders.put(id, order);
        var data = new LinkedHashMap<String, Object>();
        data.put("userId", order.userId());
        data.put("productId", order.productId());
        data.put("quantity", order.quantity());
        data.put("amount", order.amount());
        data.put("status", order.status());
        data.put("inventoryStatus", order.inventoryStatus());
        if (code != null) data.put("failureCode", code);
        if (paymentId != null) data.put("paymentId", paymentId);
        String type = status.equals("COMPLETED") ? "OrderCompleted"
                : status.equals("REJECTED") ? "OrderRejected" : "OrderReviewRequired";
        events.publish(type, id.toString(), data);
        var event = status.equals("COMPLETED") ? log.atInfo() : log.atWarn();
        event.addKeyValue("operation", "CREATE_ORDER").addKeyValue("orderId", id)
                .addKeyValue("orderStatus", status).addKeyValue("errorCode", code)
                .addKeyValue("inventoryStatus", inventoryStatus)
                .addKeyValue("durationMs", (System.nanoTime() - start) / 1_000_000)
                .log("Order finished");
        return new OrderController.Outcome(httpStatus, order);
    }
}
