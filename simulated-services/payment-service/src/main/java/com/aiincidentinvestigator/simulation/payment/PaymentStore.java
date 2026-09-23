package com.aiincidentinvestigator.simulation.payment;

import java.util.UUID;
import java.util.Map;
import com.aiincidentinvestigator.simulation.payment.events.EventPublisher;
import java.util.concurrent.ConcurrentHashMap;
import com.aiincidentinvestigator.simulation.payment.web.ApiException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

@Service
public class PaymentStore {
    private static final Logger log = LoggerFactory.getLogger(PaymentStore.class);
    private final ConcurrentHashMap<UUID, PaymentController.Payment> payments = new ConcurrentHashMap<>();
    private final SimulationPolicy simulation;

    private final EventPublisher events;

    private final PaymentMetrics metrics;

    public PaymentStore(SimulationPolicy simulation, EventPublisher events, PaymentMetrics metrics) {
        this.metrics = metrics;
        this.simulation = simulation;
        this.events = events;
    }

    public PaymentController.Payment process(PaymentController.CreatePayment request) {
        var sample = metrics.started();
        String outcome = "error";
        try {
            var payment = processPayment(request);
            outcome = payment.status().toLowerCase(java.util.Locale.ROOT);
            return payment;
        } catch (ApiException exception) {
            if (exception.code().equals("PAYMENT_INTERRUPTED")) outcome = "interrupted";
            throw exception;
        } finally {
            metrics.finished(sample, outcome);
        }
    }

    private PaymentController.Payment processPayment(PaymentController.CreatePayment request) {
        long start = System.nanoTime();
        UUID id = UUID.randomUUID();
        log.atInfo().addKeyValue("operation", "PROCESS_PAYMENT").addKeyValue("paymentId", id)
                .addKeyValue("orderId", request.orderId()).log("Payment processing started");
        try {
            simulation.delay();
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            log.atWarn().addKeyValue("operation", "PROCESS_PAYMENT").addKeyValue("paymentId", id)
                    .addKeyValue("orderId", request.orderId()).setCause(exception).log("Payment interrupted");
            events.publish("PaymentFailed", id.toString(),
                    Map.of("orderId", request.orderId(), "status", "INTERRUPTED", "reason", "PAYMENT_INTERRUPTED"));
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "PAYMENT_INTERRUPTED",
                    "Payment processing was interrupted");
        }
        boolean failed = simulation.shouldFail();
        var payment = new PaymentController.Payment(id, request.orderId(), request.userId(), request.amount(),
                failed ? "FAILED" : "SUCCEEDED");
        payments.put(id, payment);
        events.publish(failed ? "PaymentFailed" : "PaymentProcessed", id.toString(),
                Map.of("orderId", request.orderId(), "userId", request.userId(),
                        "amount", request.amount(), "status", payment.status()));
        var event = failed ? log.atWarn() : log.atInfo();
        event.addKeyValue("operation", "PROCESS_PAYMENT").addKeyValue("paymentId", id)
                .addKeyValue("orderId", request.orderId()).addKeyValue("paymentStatus", payment.status())
                .addKeyValue("durationMs", (System.nanoTime() - start) / 1_000_000)
                .log(failed ? "Simulated payment failure" : "Payment succeeded");
        return payment;
    }

    public PaymentController.Payment get(UUID id) {
        var payment = payments.get(id);
        if (payment == null) {
            log.atWarn().addKeyValue("operation", "LOOKUP_PAYMENT").addKeyValue("paymentId", id)
                    .log("Payment not found");
            throw new ApiException(HttpStatus.NOT_FOUND, "PAYMENT_NOT_FOUND", "Payment not found");
        }
        log.atInfo().addKeyValue("operation", "LOOKUP_PAYMENT").addKeyValue("paymentId", id)
                .log("Payment found");
        return payment;
    }
}
