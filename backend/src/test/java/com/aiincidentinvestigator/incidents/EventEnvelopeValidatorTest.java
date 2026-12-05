package com.aiincidentinvestigator.incidents;

import java.util.Map;
import java.util.UUID;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;

import static com.aiincidentinvestigator.incidents.Fixtures.*;
import static org.assertj.core.api.Assertions.*;

class EventEnvelopeValidatorTest {
    static Stream<DomainEvent> invalidEnvelopes() {
        var id = UUID.randomUUID();
        return Stream.of(null,
                new DomainEvent(2, id, "PaymentFailed", NOW, "corr", "payment-service", "id", Map.of()),
                new DomainEvent(1, null, "PaymentFailed", NOW, "corr", "payment-service", "id", Map.of()),
                new DomainEvent(1, id, "PaymentFailed", null, "corr", "payment-service", "id", Map.of()),
                new DomainEvent(1, id, " ", NOW, "corr", "payment-service", "id", Map.of()),
                new DomainEvent(1, id, "PaymentFailed", NOW, "corr", null, "id", Map.of()),
                new DomainEvent(1, id, "PaymentFailed", NOW, "corr", "payment-service", " ", Map.of()),
                new DomainEvent(1, id, "PaymentFailed", NOW, "corr", "payment-service", "id", null),
                new DomainEvent(1, id, "PaymentFailed", NOW, "bad key", "payment-service", "id", Map.of()),
                new DomainEvent(1, id, "PaymentFailed", NOW, "x".repeat(129), "payment-service", "id", Map.of()));
    }

    @ParameterizedTest @MethodSource("invalidEnvelopes")
    void rejectsPermanentContractViolations(DomainEvent event) {
        assertThatThrownBy(() -> EventEnvelopeValidator.validate(event))
                .isInstanceOf(InvalidEventException.class);
    }

    @Test void keyMismatchIsPermanentButUnknownEventTypeIsValid() {
        var event = event("FutureEvent", "new-service", "corr");
        assertThatCode(() -> EventEnvelopeValidator.validateKey(event, "corr")).doesNotThrowAnyException();
        assertThatThrownBy(() -> EventEnvelopeValidator.validateKey(event, "other"))
                .isInstanceOf(InvalidEventException.class);
    }

    @Test void lifecycleAllowsEntityRoutingAndHistoricalCorrelationRouting() {
        var event = event("IncidentDetected", "incident-detector", "corr");
        assertThatCode(() -> EventEnvelopeValidator.validateKey(event, event.entityId())).doesNotThrowAnyException();
        assertThatCode(() -> EventEnvelopeValidator.validateKey(event, "corr")).doesNotThrowAnyException();
    }
}
