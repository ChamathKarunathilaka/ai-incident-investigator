package com.aiincidentinvestigator.incidents;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;
import static com.aiincidentinvestigator.incidents.Incident.Type.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

class BusinessEventWindowTest {
    @Test void deduplicatesEventsAndExpiresAtWindowBoundary() {
        var window = new BusinessEventWindow(config(), CLOCK);
        var event = event("PaymentFailed","payment-service","corr-1");
        window.accept(event); window.accept(event);
        assertThat(window.events(PAYMENT_FAILURE,NOW)).containsExactly(event);
        assertThat(window.events(PAYMENT_FAILURE,NOW.plusSeconds(60))).isEmpty();
        assertThat(window.canResolve(NOW)).isFalse();
        window.caughtUp();
        assertThat(window.canResolve(NOW)).isTrue();
        assertThat(window.canResolve(NOW.plusSeconds(16))).isFalse();
        window.unavailable();
        assertThat(window.canResolve(NOW)).isFalse();
    }
    @Test void routesBusinessTypesAndIgnoresLifecycleAndWrongProducer() {
        var window = new BusinessEventWindow(config(), CLOCK);
        window.accept(event("InventoryReservationFailed","inventory-service","a"));
        window.accept(event("OrderRejected","order-service","b"));
        window.accept(event("OrderReviewRequired","order-service","c"));
        window.accept(event("IncidentDetected","incident-detector","d"));
        window.accept(event("PaymentFailed","user-service","e"));
        assertThat(window.events(INVENTORY_FAILURE,NOW)).hasSize(1);
        assertThat(window.events(ORDER_FAILURE,NOW)).hasSize(2);
        assertThat(window.events(PAYMENT_FAILURE,NOW)).isEmpty();
    }
    @Test void rejectsInvalidAndIgnoresOldOrFutureEvents() {
        var window = new BusinessEventWindow(config(), CLOCK);
        for (Instant time : List.of(NOW.minusSeconds(60), NOW.plusSeconds(1))) {
            window.accept(new DomainEvent(1, UUID.randomUUID(),"PaymentFailed",time,"a","payment-service","id",Map.of()));
        }
        assertThat(window.events(PAYMENT_FAILURE,NOW)).isEmpty();
        assertThatThrownBy(() -> window.accept(new DomainEvent(2, UUID.randomUUID(),"PaymentFailed",NOW,"a","payment-service","id",Map.of())))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
