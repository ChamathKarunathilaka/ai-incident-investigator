package com.aiincidentinvestigator.incidents;

import java.util.*;
import java.util.concurrent.CompletableFuture;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.kafka.core.KafkaTemplate;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import static com.aiincidentinvestigator.incidents.Incident.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

class KafkaIntegrationTest {
    @Test void unexpectedProcessingFailureEscapesInsteadOfBeingSkipped() throws Exception {
        var window = mock(BusinessEventWindow.class);
        var event = event("PaymentFailed", "payment-service", "corr");
        var failure = new IllegalStateException("storage unavailable");
        doThrow(failure).when(window).accept(any(), anyString(), anyInt(), anyLong());
        var listener = new BusinessEventListener(mapper, window);
        assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>(
                "incident-events", 0, 0, "corr", mapper.writeValueAsString(event))))
                .isSameAs(failure);
        verify(window).unavailable();
    }

    @Test void nullPayloadAndJsonNullAreRejectedWithoutEnteringWindow() {
        var window = mock(BusinessEventWindow.class);
        var listener = new BusinessEventListener(mapper, window);
        assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>("incident-events", 0, 0, "corr", null)))
                .isInstanceOf(InvalidEventException.class);
        assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>("incident-events", 0, 1, "corr", "null")))
                .isInstanceOf(InvalidEventException.class);
        verify(window, never()).accept(any(), anyString(), anyInt(), anyLong());
    }
    ObjectMapper mapper = new ObjectMapper().registerModule(new JavaTimeModule()).disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
    @Test @SuppressWarnings("unchecked")
    void lifecycleEnvelopeContainsStableEntityAndCorrectCorrelation() throws Exception {
        KafkaTemplate<String,String> kafka = mock(KafkaTemplate.class);
        when(kafka.send(anyString(),anyString(),anyString())).thenReturn(new CompletableFuture<>());
        var publisher = new KafkaLifecyclePublisher(kafka,mapper,Runnable::run,CLOCK,"incident-events");
        UUID id = UUID.randomUUID();
        var incident = new Incident(id,NOW,NOW,null,Type.PAYMENT_FAILURE,Severity.HIGH,"payment-service",null,
                "title","description",Status.OPEN,List.of(),"corr",Source.KAFKA);
        publisher.publish("IncidentDetected",incident);
        var store = new InMemoryIncidentStore();
        store.create(new Key(Type.PAYMENT_FAILURE,"payment-service",null),incident);
        publisher.publish("IncidentResolved",store.resolve(id,NOW.plusSeconds(1)));
        var json = ArgumentCaptor.forClass(String.class);
        verify(kafka,times(2)).send(eq("incident-events"),eq(id.toString()),json.capture());
        var detected = mapper.readValue(json.getAllValues().get(0),DomainEvent.class);
        var resolved = mapper.readValue(json.getAllValues().get(1),DomainEvent.class);
        assertThat(detected.schemaVersion()).isEqualTo(1);
        assertThat(detected.entityId()).isEqualTo(id.toString());
        assertThat(detected.eventType()).isEqualTo("IncidentDetected");
        assertThat(resolved.eventType()).isEqualTo("IncidentResolved");
        assertThat(resolved.eventId()).isNotEqualTo(detected.eventId());
        assertThat(resolved.data().get("status")).isEqualTo("RESOLVED");
        assertThat(detected.serviceName()).isEqualTo("incident-detector");
    }
    @Test void listenerPreservesValidCorrelationSkipsMalformedAndDoesNotLoop() throws Exception {
        var window = new BusinessEventWindow(config(),CLOCK);
        var listener = new BusinessEventListener(mapper,window);
        var event = event("PaymentFailed","payment-service","corr");
        listener.receive(new ConsumerRecord<>("incident-events",0,0,"corr",mapper.writeValueAsString(event)));
        assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>("incident-events",0,1,"bad",mapper.writeValueAsString(event))))
                .isInstanceOf(InvalidEventException.class);
        assertThatThrownBy(() -> listener.receive(new ConsumerRecord<>("incident-events",0,2,"corr","invalid json")))
                .isInstanceOf(InvalidEventException.class);
        listener.receive(new ConsumerRecord<>("incident-events",0,3,"corr",mapper.writeValueAsString(event("IncidentDetected","incident-detector","corr"))));
        assertThat(window.events(Type.PAYMENT_FAILURE,NOW)).containsExactly(event);
    }
    @Test @SuppressWarnings("unchecked")
    void unavailableProducerDoesNotThrowOrChangeIncidentState() {
        KafkaTemplate<String,String> kafka = mock(KafkaTemplate.class);
        when(kafka.send(anyString(),anyString(),anyString())).thenThrow(new IllegalStateException("offline"));
        var publisher = new KafkaLifecyclePublisher(kafka,mapper,Runnable::run,CLOCK,"incident-events");
        var incident = new Incident(UUID.randomUUID(),NOW,NOW,null,Type.HIGH_LATENCY,Severity.MEDIUM,
                "payment-service",null,"title","description",Status.OPEN,List.of(),null,Source.PROMETHEUS);
        assertThatCode(() -> publisher.publish("IncidentDetected",incident)).doesNotThrowAnyException();
        assertThat(incident.status()).isEqualTo(Status.OPEN);
    }

    @Test @SuppressWarnings("unchecked")
    void recoveryRequiresConfirmedConsumerProgressAndLiveBroker() {
        var window = new BusinessEventWindow(config(),CLOCK);
        var listener = new BusinessEventListener(mapper,window);
        var idle = mock(org.springframework.kafka.event.ListenerContainerIdleEvent.class);
        org.apache.kafka.clients.consumer.Consumer<String,String> consumer = mock(org.apache.kafka.clients.consumer.Consumer.class);
        var partition = new org.apache.kafka.common.TopicPartition("incident-events",0);
        when(idle.getListenerId()).thenReturn("incident-detector-0");
        doReturn(consumer).when(idle).getConsumer();
        when(consumer.assignment()).thenReturn(Set.of(partition));
        when(consumer.partitionsFor("incident-events")).thenReturn(List.of(
                new org.apache.kafka.common.PartitionInfo("incident-events", 0, null, null, null)));
        when(consumer.endOffsets(anySet(),any(java.time.Duration.class))).thenReturn(Map.of(partition,5L));
        when(consumer.position(partition)).thenReturn(4L);
        listener.idle(idle);
        assertThat(window.canResolve(NOW)).isFalse();
        when(consumer.position(partition)).thenReturn(5L);
        listener.idle(idle);
        assertThat(window.canResolve(NOW)).isTrue();
        when(consumer.partitionsFor("incident-events")).thenReturn(List.of(
                new org.apache.kafka.common.PartitionInfo("incident-events", 0, null, null, null),
                new org.apache.kafka.common.PartitionInfo("incident-events", 1, null, null, null)));
        listener.idle(idle);
        assertThat(window.canResolve(NOW)).isFalse();
        when(consumer.endOffsets(anySet(),any(java.time.Duration.class))).thenThrow(new IllegalStateException("offline"));
        listener.idle(idle);
        assertThat(window.canResolve(NOW)).isFalse();
    }
}
