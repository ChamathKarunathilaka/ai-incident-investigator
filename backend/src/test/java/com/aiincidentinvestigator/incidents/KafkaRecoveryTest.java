package com.aiincidentinvestigator.incidents;

import java.util.concurrent.CompletableFuture;
import org.apache.kafka.clients.consumer.Consumer;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.clients.producer.RecordMetadata;
import org.apache.kafka.common.TopicPartition;
import org.junit.jupiter.api.Test;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.MessageListenerContainer;
import org.springframework.kafka.support.SendResult;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class KafkaRecoveryTest {
    @Test @SuppressWarnings("unchecked")
    void recoveryRequiresAcknowledgedDltPublication() {
        KafkaTemplate<String, String> kafka = mock(KafkaTemplate.class);
        when(kafka.send(any(ProducerRecord.class))).thenReturn(CompletableFuture.completedFuture(
                new SendResult<>(new ProducerRecord<>("test-dlt", "corr", "bad-json"),
                        new RecordMetadata(new TopicPartition("test-dlt", 0), 0, 0, 0, 0, 0))));
        var handler = new KafkaConsumerConfiguration().kafkaErrorHandler(kafka, "test-dlt", 0, 2);
        var record = new ConsumerRecord<>("incident-events", 0, 7, "corr", "bad-json");
        assertThat(handler.handleOne(new InvalidEventException("invalid"), record,
                mock(Consumer.class), mock(MessageListenerContainer.class))).isTrue();
        var captor = org.mockito.ArgumentCaptor.forClass(ProducerRecord.class);
        verify(kafka).send(captor.capture());
        assertThat(captor.getValue().value()).isEqualTo("bad-json");
        assertThat(captor.getValue().headers().lastHeader(
                org.springframework.kafka.support.KafkaHeaders.DLT_ORIGINAL_OFFSET)).isNotNull();

        when(kafka.send(any(ProducerRecord.class))).thenReturn(
                CompletableFuture.failedFuture(new IllegalStateException("broker down")));
        assertThat(handler.handleOne(new InvalidEventException("invalid"), record,
                mock(Consumer.class), mock(MessageListenerContainer.class))).isFalse();
    }
}
