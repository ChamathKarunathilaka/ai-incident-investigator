package com.aiincidentinvestigator.incidents;

import java.util.*;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;
import static com.aiincidentinvestigator.incidents.Incident.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

class DetectionRulesTest {
    DetectionRules rules = new DetectionRules(config());
    DetectionRules.MetricSnapshot sample(Boolean up, double requests, double errors, double duration, double downstream) {
        return new DetectionRules.MetricSnapshot("order-service", up, requests, errors, duration, Map.of("payment-service", downstream));
    }
    DetectionRules.Decision decision(Type type, DetectionRules.MetricSnapshot sample) {
        return rules.metrics(sample, NOW).stream().filter(d -> d.key().type() == type).findFirst().orElseThrow();
    }
    @Test void availabilityRequiresContinuousDurationAndRecovers() {
        assertThat(rules.metrics(sample(false,0,0,0,0), NOW)).isEmpty();
        assertThat(rules.metrics(sample(false,0,0,0,0), NOW.plusMillis(14999))).isEmpty();
        var fault = rules.metrics(sample(false,0,0,0,0), NOW.plusSeconds(15)).getFirst();
        assertThat(fault.abnormal()).isTrue();
        assertThat(fault.severity()).isEqualTo(Severity.CRITICAL);
        assertThat(fault.key().service()).isEqualTo("order-service");
        assertThat(rules.metrics(sample(true,0,0,0,0), NOW.plusSeconds(16)).getFirst().abnormal()).isFalse();
    }
    @Test void unknownTelemetryNeitherDetectsNorResolvesAndBreaksContinuity() {
        rules.metrics(sample(false,0,0,0,0), NOW);
        assertThat(rules.metrics(sample(null,0,0,0,0), NOW.plusSeconds(14))).isEmpty();
        assertThat(rules.metrics(sample(false,0,0,0,0), NOW.plusSeconds(20))).isEmpty();
    }
    @Test void errorRateBoundaryIsStrictAndRequiresTraffic() {
        assertThat(decision(Type.HIGH_ERROR_RATE, sample(true,5,1,0,0)).abnormal()).isFalse();
        assertThat(decision(Type.HIGH_ERROR_RATE, sample(true,5,2,0,0)).abnormal()).isTrue();
        assertThat(decision(Type.HIGH_ERROR_RATE, sample(true,4,4,0,0)).abnormal()).isFalse();
        assertThat(decision(Type.HIGH_ERROR_RATE, sample(true,0,0,0,0)).abnormal()).isFalse();
    }
    @Test void latencyBoundaryIsStrictAndRequiresTraffic() {
        assertThat(decision(Type.HIGH_LATENCY, sample(true,5,0,5,0)).abnormal()).isFalse();
        var high = decision(Type.HIGH_LATENCY, sample(true,5,0,5.1,0));
        assertThat(high.abnormal()).isTrue();
        assertThat(high.severity()).isEqualTo(Severity.MEDIUM);
        assertThat(decision(Type.HIGH_LATENCY, sample(true,4,0,10,0)).abnormal()).isFalse();
    }
    @Test void downstreamUsesInclusiveCountAndKeepsDependency() {
        assertThat(decision(Type.DOWNSTREAM_FAILURE, sample(true,5,0,0,2)).abnormal()).isFalse();
        var found = rules.metrics(sample(true,5,0,0,3), NOW).stream()
                .filter(d -> d.key().type() == Type.DOWNSTREAM_FAILURE && d.abnormal()).findFirst().orElseThrow();
        assertThat(found.key().downstream()).isEqualTo("payment-service");
        assertThat(found.severity()).isEqualTo(Severity.HIGH);
    }
    @Test void allBusinessRulesHaveBoundariesAndCorrelatedEvidence() {
        for (Type type : List.of(Type.PAYMENT_FAILURE, Type.INVENTORY_FAILURE, Type.ORDER_FAILURE)) {
            var events = List.of(event("PaymentFailed","payment-service","corr-1"),
                    event("PaymentFailed","payment-service","corr-2"), event("PaymentFailed","payment-service","corr-3"));
            assertThat(rules.business(type,"payment-service",events.subList(0,2),NOW).abnormal()).isFalse();
            var high = rules.business(type,"payment-service",events,NOW);
            assertThat(high.abnormal()).isTrue();
            assertThat(high.severity()).isEqualTo(Severity.HIGH);
            assertThat(high.correlationId()).isEqualTo("corr-3");
            assertThat(high.evidence()).hasSize(4);
            assertThat(high.evidence().getLast().eventId()).isEqualTo(events.getLast().eventId());
        }
    }
}
