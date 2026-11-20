package com.aiincidentinvestigator.tools;

import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import org.apache.kafka.clients.consumer.*;
import org.apache.kafka.clients.producer.*;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.header.internals.RecordHeaders;

/** Operator CLI: reads one exact DLT coordinate, never commits consumer offsets. */
public final class DeadLetterReplay {
    private DeadLetterReplay() {}

    public record Options(String bootstrap, String source, int partition, long offset,
            String target, boolean execute) {
        public Options {
            if (bootstrap == null || bootstrap.isBlank() || source == null || !source.endsWith("-dlt")
                    || partition < 0 || offset < 0 || target == null || target.isBlank()
                    || target.equals(source) || target.endsWith("-dlt"))
                throw new IllegalArgumentException("Supply a DLT source, exact nonnegative coordinate and a non-DLT target");
        }
    }

    public static Options parse(String[] args) {
        var values = new HashMap<String, String>();
        boolean execute = false;
        for (int i = 0; i < args.length; i++) {
            if ("--execute".equals(args[i])) { execute = true; continue; }
            if (!Set.of("--bootstrap", "--source", "--partition", "--offset", "--target").contains(args[i])
                    || i + 1 == args.length) throw new IllegalArgumentException("Unknown or incomplete argument");
            if (values.put(args[i], args[++i]) != null) throw new IllegalArgumentException("Duplicate argument");
        }
        return new Options(values.getOrDefault("--bootstrap", "localhost:9092"), values.get("--source"),
                Integer.parseInt(values.getOrDefault("--partition", "-1")),
                Long.parseLong(values.getOrDefault("--offset", "-1")),
                values.getOrDefault("--target", "incident-events"), execute);
    }

    public static ConsumerRecord<byte[], byte[]> select(Consumer<byte[], byte[]> consumer, Options options) {
        var partition = new TopicPartition(options.source(), options.partition());
        consumer.assign(java.util.List.of(partition));
        consumer.seek(partition, options.offset());
        long deadline = System.nanoTime() + Duration.ofSeconds(10).toNanos();
        while (System.nanoTime() < deadline) {
            for (var record : consumer.poll(Duration.ofSeconds(1))) {
                if (record.offset() == options.offset()) return record;
                if (record.offset() > options.offset()) throw new IllegalStateException("Requested offset is unavailable");
            }
        }
        throw new IllegalStateException("Requested record was not available before the timeout");
    }

    public static void replay(ConsumerRecord<byte[], byte[]> record, Options options,
            Producer<byte[], byte[]> producer, PrintStream output) throws Exception {
        output.printf("source=%s partition=%d offset=%d bytes=%d execute=%s%n", record.topic(),
                record.partition(), record.offset(), record.value() == null ? 0 : record.value().length, options.execute());
        if (!options.execute()) return;
        var headers = new RecordHeaders(record.headers().toArray());
        var countHeader = headers.lastHeader("investigator-replay-count");
        int count = countHeader == null ? 0 : Integer.parseInt(new String(countHeader.value(), StandardCharsets.UTF_8));
        if (count < 0 || count >= 3) throw new IllegalStateException("Replay limit reached; investigate manually");
        headers.remove("investigator-replay-count");
        headers.add("investigator-replay-count", Integer.toString(count + 1).getBytes(StandardCharsets.UTF_8));
        headers.add("investigator-replay-source", (record.topic() + ":" + record.partition() + ":" + record.offset())
                .getBytes(StandardCharsets.UTF_8));
        producer.send(new ProducerRecord<>(options.target(), null, null, record.key(), record.value(), headers))
                .get(10, TimeUnit.SECONDS);
        output.println("Replay acknowledged by Kafka");
    }

    public static void main(String[] args) throws Exception {
        var options = parse(args);
        Map<String, Object> consumerSettings = new HashMap<>();
        consumerSettings.put("bootstrap.servers", options.bootstrap());
        consumerSettings.put("enable.auto.commit", false);
        consumerSettings.put("auto.offset.reset", "none");
        consumerSettings.put("default.api.timeout.ms", 5000);
        consumerSettings.put("key.deserializer", "org.apache.kafka.common.serialization.ByteArrayDeserializer");
        consumerSettings.put("value.deserializer", "org.apache.kafka.common.serialization.ByteArrayDeserializer");
        try (var consumer = new KafkaConsumer<byte[], byte[]>(consumerSettings)) {
            var record = select(consumer, options);
            if (!options.execute()) { replay(record, options, null, System.out); return; }
            Map<String, Object> settings = new HashMap<>();
            settings.put("bootstrap.servers", options.bootstrap());
            settings.put("key.serializer", "org.apache.kafka.common.serialization.ByteArraySerializer");
            settings.put("value.serializer", "org.apache.kafka.common.serialization.ByteArraySerializer");
            settings.put("acks", "all"); settings.put("enable.idempotence", true);
            settings.put("max.block.ms", 5000); settings.put("delivery.timeout.ms", 10000);
            settings.put("request.timeout.ms", 5000);
            try (var producer = new KafkaProducer<byte[], byte[]>(settings)) {
                replay(record, options, producer, System.out);
            }
        }
    }
}
