package com.aiincidentinvestigator.simulation.order;

import java.math.BigDecimal;
import java.net.URI;
import java.util.UUID;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/orders")
public class OrderController {
    private final OrderWorkflow workflow;

    public OrderController(OrderWorkflow workflow) { this.workflow = workflow; }

    public record CreateOrder(@NotNull UUID userId,
            @NotBlank @Pattern(regexp = "[A-Za-z0-9_-]{1,64}") String productId,
            @Min(1) @Max(1000000) int quantity,
            @NotNull @DecimalMin("0.01") @Digits(integer = 10, fraction = 2) BigDecimal amount) {}

    public record Order(UUID id, UUID userId, String productId, int quantity, BigDecimal amount,
                        String status, String failureCode, UUID paymentId, String inventoryStatus) {}
    public record Outcome(int httpStatus, Order order) {}

    @PostMapping
    public ResponseEntity<Order> create(@Valid @RequestBody CreateOrder request) {
        Outcome outcome = workflow.create(request);
        return ResponseEntity.status(outcome.httpStatus())
                .location(URI.create("/api/orders/" + outcome.order().id())).body(outcome.order());
    }

    @GetMapping("/{id}")
    public Order get(@PathVariable UUID id) { return workflow.get(id); }
}
