package com.aiincidentinvestigator.simulation.inventory;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import com.aiincidentinvestigator.simulation.inventory.events.EventPublisher;
import com.aiincidentinvestigator.simulation.inventory.web.ApiException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

@Service
public class InventoryStore {
    private static final Logger log = LoggerFactory.getLogger(InventoryStore.class);
    private final Map<String, Integer> stock = new HashMap<>();
    private final Map<UUID, HeldReservation> reservations = new HashMap<>();

    private record HeldReservation(String productId, int quantity, boolean released) {}

    private final EventPublisher events;

    private final InventoryMetrics metrics;

    public InventoryStore(InventoryProperties properties, EventPublisher events, InventoryMetrics metrics) {
        this.metrics = metrics;
        this.events = events;
        stock.put("SKU-001", properties.initialStock());
        stock.put("SKU-002", properties.initialStock());
    }

    public synchronized InventoryController.Product get(String productId) {
        int available = available(productId);
        log.atInfo().addKeyValue("operation", "LOOKUP_INVENTORY").addKeyValue("productId", productId)
                .addKeyValue("availableQuantity", available).log("Inventory found");
        return new InventoryController.Product(productId, available);
    }

    // The stock check and mutation must be atomic across concurrent HTTP requests.
    public synchronized InventoryController.Reservation reserve(
            String productId, InventoryController.ReserveRequest request) {
        metrics.attempted();
        try {
            return reserveStock(productId, request);
        } catch (ApiException exception) {
            metrics.failed(exception.code());
            events.publish("InventoryReservationFailed", request.reservationId().toString(),
                    Map.of("productId", productId, "quantity", request.quantity(),
                            "reservationId", request.reservationId(), "reason", exception.code()));
            throw exception;
        }
    }

    private InventoryController.Reservation reserveStock(
            String productId, InventoryController.ReserveRequest request) {
        int available = available(productId);
        HeldReservation existing = reservations.get(request.reservationId());
        if (existing != null) {
            if (!existing.productId().equals(productId) || existing.quantity() != request.quantity()
                    || existing.released()) {
                throw new ApiException(HttpStatus.CONFLICT, "RESERVATION_CONFLICT",
                        "Reservation ID has already been used");
            }
            metrics.reused();
            return view(request.reservationId(), existing);
        }
        if (available < request.quantity()) {
            log.atWarn().addKeyValue("operation", "RESERVE_INVENTORY")
                    .addKeyValue("productId", productId).addKeyValue("reservationId", request.reservationId())
                    .addKeyValue("quantity", request.quantity()).addKeyValue("availableQuantity", available)
                    .log("Insufficient inventory");
            throw new ApiException(HttpStatus.CONFLICT, "INSUFFICIENT_INVENTORY", "Insufficient inventory");
        }
        var held = new HeldReservation(productId, request.quantity(), false);
        stock.put(productId, available - request.quantity());
        reservations.put(request.reservationId(), held);
        metrics.reserved();
        events.publish("InventoryReserved", request.reservationId().toString(),
                Map.of("productId", productId, "quantity", request.quantity(),
                        "reservationId", request.reservationId(), "availableQuantity", stock.get(productId)));
        log.atInfo().addKeyValue("operation", "RESERVE_INVENTORY")
                .addKeyValue("productId", productId).addKeyValue("reservationId", request.reservationId())
                .addKeyValue("quantity", request.quantity())
                .addKeyValue("availableQuantity", stock.get(productId)).log("Inventory reserved");
        return view(request.reservationId(), held);
    }

    public synchronized InventoryController.Reservation release(String productId, UUID reservationId) {
        available(productId);
        HeldReservation held = reservations.get(reservationId);
        if (held == null || !held.productId().equals(productId)) {
            throw new ApiException(HttpStatus.NOT_FOUND, "RESERVATION_NOT_FOUND", "Reservation not found");
        }
        if (!held.released()) {
            stock.put(productId, stock.get(productId) + held.quantity());
            held = new HeldReservation(productId, held.quantity(), true);
            reservations.put(reservationId, held);
            metrics.released();
            events.publish("InventoryReleased", reservationId.toString(),
                    Map.of("productId", productId, "quantity", held.quantity(),
                            "reservationId", reservationId, "availableQuantity", stock.get(productId)));
        }
        log.atInfo().addKeyValue("operation", "RELEASE_INVENTORY")
                .addKeyValue("productId", productId).addKeyValue("reservationId", reservationId)
                .addKeyValue("availableQuantity", stock.get(productId)).log("Inventory released");
        return view(reservationId, held);
    }

    private int available(String productId) {
        Integer available = stock.get(productId);
        if (available == null) {
            log.atWarn().addKeyValue("operation", "LOOKUP_INVENTORY")
                    .addKeyValue("productId", productId).log("Product not found");
            throw new ApiException(HttpStatus.NOT_FOUND, "PRODUCT_NOT_FOUND", "Product not found");
        }
        return available;
    }

    private InventoryController.Reservation view(UUID id, HeldReservation held) {
        return new InventoryController.Reservation(id, held.productId(), held.quantity(),
                held.released() ? "RELEASED" : "RESERVED", stock.get(held.productId()));
    }
}
