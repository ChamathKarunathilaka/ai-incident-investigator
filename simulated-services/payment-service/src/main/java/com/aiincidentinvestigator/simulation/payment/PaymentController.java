package com.aiincidentinvestigator.simulation.payment;

import java.math.BigDecimal;
import java.net.URI;
import java.util.UUID;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/payments")
public class PaymentController {
    private final PaymentStore store;

    public PaymentController(PaymentStore store) { this.store = store; }

    public record CreatePayment(@NotNull UUID orderId, @NotNull UUID userId,
                                @NotNull @DecimalMin("0.01") @Digits(integer = 10, fraction = 2) BigDecimal amount) {}
    public record Payment(UUID id, UUID orderId, UUID userId, BigDecimal amount, String status) {}

    @PostMapping
    public ResponseEntity<Payment> create(@Valid @RequestBody CreatePayment request) {
        Payment payment = store.process(request);
        return ResponseEntity.status(payment.status().equals("SUCCEEDED") ? 201 : 422)
                .location(URI.create("/api/payments/" + payment.id())).body(payment);
    }

    @GetMapping("/{id}")
    public Payment get(@PathVariable UUID id) { return store.get(id); }
}
