package com.aiincidentinvestigator.simulation.inventory;

import java.util.UUID;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.NotNull;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/inventory")
public class InventoryController {
    private final InventoryStore store;

    public InventoryController(InventoryStore store) { this.store = store; }

    public record ReserveRequest(@NotNull UUID reservationId, @Min(1) @Max(1000000) int quantity) {}
    public record ReleaseRequest(@NotNull UUID reservationId) {}
    public record Product(String productId, int availableQuantity) {}
    public record Reservation(UUID reservationId, String productId, int quantity,
                              String status, int availableQuantity) {}

    @GetMapping("/{productId}")
    public Product get(@PathVariable String productId) { return store.get(productId); }

    @PostMapping("/{productId}/reserve")
    public Reservation reserve(@PathVariable String productId, @Valid @RequestBody ReserveRequest request) {
        return store.reserve(productId, request);
    }

    @PostMapping("/{productId}/release")
    public Reservation release(@PathVariable String productId, @Valid @RequestBody ReleaseRequest request) {
        return store.release(productId, request.reservationId());
    }
}
