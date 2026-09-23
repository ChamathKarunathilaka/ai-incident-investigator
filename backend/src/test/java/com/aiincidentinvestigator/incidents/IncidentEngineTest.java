package com.aiincidentinvestigator.incidents;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import static com.aiincidentinvestigator.incidents.Incident.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

class IncidentEngineTest {
    final IncidentStore store = new InMemoryIncidentStore();
    final IncidentLifecyclePublisher publisher = mock(IncidentLifecyclePublisher.class);
    final PrometheusTelemetry telemetry = mock(PrometheusTelemetry.class);
    final BusinessEventWindow events = new BusinessEventWindow(config(), CLOCK);
    final DetectionRules rules = new DetectionRules(config());
    final IncidentDetectionEngine engine = new IncidentDetectionEngine(config(),rules,telemetry,events,store,publisher,CLOCK);
    DetectionRules.Decision fault(Type type, boolean active) {
        return new DetectionRules.Decision(new Key(type,"payment-service",null),active,Severity.HIGH,
                Source.KAFKA,"Repeated failure",List.of(new Evidence(NOW,"PaymentFailed",3,3,60,"test",UUID.randomUUID(),"corr")), "corr");
    }
    @Test void deduplicatesResolvesAndReopensWithNewId() {
        var fault = fault(Type.PAYMENT_FAILURE,true);
        engine.apply(fault); engine.apply(fault); engine.apply(fault);
        assertThat(store.list()).hasSize(1);
        var first = store.list().getFirst();
        assertThat(store.find(first.incidentId())).contains(first);
        assertThat(first.correlationId()).isEqualTo("corr");
        verify(publisher,times(1)).publish(eq("IncidentDetected"),any());
        engine.apply(fault(Type.PAYMENT_FAILURE,false));
        engine.apply(fault(Type.PAYMENT_FAILURE,false));
        assertThat(store.find(first.incidentId()).orElseThrow().status()).isEqualTo(Status.RESOLVED);
        assertThat(store.active(fault.key())).isEmpty();
        verify(publisher,times(1)).publish(eq("IncidentResolved"),any());
        engine.apply(fault);
        assertThat(store.list()).hasSize(2);
        assertThat(store.active(fault.key()).orElseThrow().incidentId()).isNotEqualTo(first.incidentId());
    }
    @Test void distinctConditionsAreSimultaneous() {
        engine.apply(fault(Type.PAYMENT_FAILURE,true)); engine.apply(fault(Type.ORDER_FAILURE,true));
        assertThat(store.list()).hasSize(2).allMatch(i -> i.status() == Status.OPEN);
    }
    @Test void prometheusOutageDoesNotResolveButKafkaStillDetects() {
        when(telemetry.read()).thenThrow(new IllegalStateException("offline"));
        engine.apply(fault(Type.HIGH_LATENCY,true));
        for(int i=0;i<3;i++) events.accept(event("PaymentFailed","payment-service","corr-"+i));
        engine.evaluate();
        assertThat(store.list()).hasSize(2).allMatch(i -> i.status() == Status.OPEN);
    }
    @Test void unknownKafkaStateCannotFalselyResolveBusinessIncident() {
        when(telemetry.read()).thenReturn(List.of());
        engine.apply(fault(Type.PAYMENT_FAILURE,true));
        engine.evaluate();
        assertThat(store.list().getFirst().status()).isEqualTo(Status.OPEN);
        events.caughtUp();
        engine.evaluate();
        assertThat(store.list().getFirst().status()).isEqualTo(Status.RESOLVED);
    }
}
