package com.aiincidentinvestigator.tools;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CompletableFuture;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.*;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class DeadLetterReplayTest {
    @Test @SuppressWarnings("unchecked")
    void inspectionNeverPublishesAndReplayPreservesBytesAndIdentity() throws Exception {
        Producer<byte[], byte[]> producer = mock(Producer.class);
        var options = new DeadLetterReplay.Options("localhost:9092", "incident-events.detector-dlt", 0, 7, "incident-events", false);
        var record = new ConsumerRecord<>(options.source(), 0, 7, "corr".getBytes(StandardCharsets.UTF_8),
                "{\"eventId\":\"stable\"}".getBytes(StandardCharsets.UTF_8));
        var output = new PrintStream(new ByteArrayOutputStream());
        DeadLetterReplay.replay(record, options, producer, output);
        verifyNoInteractions(producer);
        when(producer.send(any())).thenReturn(CompletableFuture.completedFuture(null));
        var execute = new DeadLetterReplay.Options(options.bootstrap(), options.source(), 0, 7, options.target(), true);
        DeadLetterReplay.replay(record, execute, producer, output);
        var captor = org.mockito.ArgumentCaptor.forClass(ProducerRecord.class);
        verify(producer).send(captor.capture());
        assertThat(captor.getValue().value()).isEqualTo(record.value());
        assertThat(captor.getValue().key()).isEqualTo(record.key());
        assertThat(captor.getValue().headers().lastHeader("investigator-replay-source")).isNotNull();
        assertThat(record.headers().lastHeader("investigator-replay-count")).isNull();
        when(producer.send(any())).thenReturn(CompletableFuture.failedFuture(new IllegalStateException("offline")));
        assertThatThrownBy(() -> DeadLetterReplay.replay(record, execute, producer, output))
                .isInstanceOf(java.util.concurrent.ExecutionException.class);
    }

    @Test void invalidCoordinatesAndUnsafeTargetsAreRejected() {
        assertThatThrownBy(() -> DeadLetterReplay.parse(new String[]{"--source", "incident-events"}))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(DeadLetterReplay.parse(new String[]{"--source", "incident-events.detector-dlt",
                "--partition", "0", "--offset", "7"}).execute()).isFalse();
    }

    @Test void replayLimitPreventsRepeatedPoisonRecordLoops() {
        var record = new ConsumerRecord<byte[], byte[]>("test-dlt", 0, 1, null, new byte[]{1});
        record.headers().add("investigator-replay-count", "3".getBytes(StandardCharsets.UTF_8));
        var options = new DeadLetterReplay.Options("localhost:9092", "test-dlt", 0, 1, "incident-events", true);
        assertThatThrownBy(() -> DeadLetterReplay.replay(record, options, null,
                new PrintStream(new ByteArrayOutputStream())))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("Replay limit");
    }
}
