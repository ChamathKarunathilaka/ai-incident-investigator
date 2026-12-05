package com.aiincidentinvestigator.incidents;

import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;
import java.util.function.Predicate;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.kafka.clients.admin.*;
import org.apache.kafka.clients.consumer.*;
import org.apache.kafka.clients.producer.*;
import org.apache.kafka.common.TopicPartition;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import static org.assertj.core.api.Assertions.*;

@SpringBootTest(properties = {"incident-detection.enabled=false", "events.retry-delay-ms=100"})
@ActiveProfiles("postgres")
@EnabledIfEnvironmentVariable(named = "KAFKA_TEST_BOOTSTRAP", matches = ".+")
class KafkaPostgresReliabilityTest {
    private static final String TOPIC = "day2-reliability-events";
    private static final String DLT = TOPIC + ".detector-dlt";
    private static final String GROUP = "day2-reliability-detector";
    @DynamicPropertySource static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> System.getenv("POSTGRES_TEST_URL"));
        registry.add("spring.datasource.username", () -> System.getenv("POSTGRES_TEST_USER"));
        registry.add("spring.datasource.password", () -> System.getenv("POSTGRES_TEST_PASSWORD"));
        registry.add("spring.kafka.bootstrap-servers", () -> System.getenv("KAFKA_TEST_BOOTSTRAP"));
        registry.add("spring.kafka.consumer.group-id", () -> GROUP);
        registry.add("events.topic", () -> TOPIC);
        registry.add("events.dlt-topic", () -> DLT);
    }
    @Autowired JdbcTemplate jdbc;
    @Autowired IncidentStore store;
    @Autowired ObjectMapper mapper;
    @Autowired DetectionProperties config;
    @Autowired KafkaTemplate<String, String> kafka;
    @Autowired KafkaListenerEndpointRegistry listeners;
    @Autowired PlatformTransactionManager manager;
    @Autowired org.springframework.kafka.listener.DefaultErrorHandler errorHandler;

    @Test void transientProcessingFailureRetriesBeforeDurableIntakeSucceeds() throws Exception {
        topics();
        var correlation = "retry-" + UUID.randomUUID();
        var event = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", Instant.now(),
                correlation, "payment-service", "payment", Map.of());
        var attempts = new java.util.concurrent.atomic.AtomicInteger();
        var intake = new BusinessEventListener(mapper,
                new PostgresBusinessEventWindow(config, Clock.systemUTC(), jdbc, mapper));
        var properties = new org.springframework.kafka.listener.ContainerProperties(TOPIC);
        properties.setGroupId("retry-check-" + UUID.randomUUID());
        properties.setAckMode(org.springframework.kafka.listener.ContainerProperties.AckMode.RECORD);
        properties.setMessageListener((org.springframework.kafka.listener.MessageListener<String, String>) record -> {
            if (!correlation.equals(record.key())) return;
            if (attempts.incrementAndGet() < 3)
                throw new org.springframework.dao.TransientDataAccessResourceException("Injected temporary intake failure");
            intake.receive(record);
        });
        var factory = new org.springframework.kafka.core.DefaultKafkaConsumerFactory<String, String>(Map.of(
                "bootstrap.servers", System.getenv("KAFKA_TEST_BOOTSTRAP"), "enable.auto.commit", false,
                "auto.offset.reset", "earliest", "key.deserializer", "org.apache.kafka.common.serialization.StringDeserializer",
                "value.deserializer", "org.apache.kafka.common.serialization.StringDeserializer"));
        var container = new org.springframework.kafka.listener.KafkaMessageListenerContainer<>(factory, properties);
        container.setCommonErrorHandler(errorHandler);
        try {
            container.start();
            kafka.send(TOPIC, correlation, mapper.writeValueAsString(event)).get(10, TimeUnit.SECONDS);
            await(() -> count(event.eventId()) == 1);
            assertThat(attempts.get()).isEqualTo(3);
        } finally { container.stop(); }
    }

    @AfterEach void stopConsumer() { listeners.getListenerContainer("incident-detector").stop(); }

    @Test void realIntakeDeduplicatesAcrossRestartAndCommitsAfterDltRecovery() throws Exception {
        topics();
        listeners.getListenerContainer("incident-detector").start();
        var event = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", Instant.now(),
                "integration", "payment-service", "payment", Map.of());
        String payload = mapper.writeValueAsString(event);
        kafka.send(TOPIC, "integration", payload).get(10, TimeUnit.SECONDS);
        kafka.send(TOPIC, "integration", payload).get(10, TimeUnit.SECONDS);
        await(() -> count(event.eventId()) == 1);
        listeners.getListenerContainer("incident-detector").stop();
        var restored = new PostgresBusinessEventWindow(config, Clock.systemUTC(), jdbc, mapper);
        assertThat(restored.events(Incident.Type.PAYMENT_FAILURE, Instant.now())).contains(event);
        listeners.getListenerContainer("incident-detector").start();
        var bad = kafka.send(TOPIC, "integration", "malformed-" + UUID.randomUUID()).get(10, TimeUnit.SECONDS);
        var dead = read(DLT, record -> record.value().startsWith("malformed-")
                && originalOffset(record) == bad.getRecordMetadata().offset());
        assertThat(dead.headers().lastHeader(org.springframework.kafka.support.KafkaHeaders.DLT_EXCEPTION_FQCN)).isNotNull();
        await(() -> committed(bad.getRecordMetadata().partition()) > bad.getRecordMetadata().offset());
    }

    @Test void failedDltPublicationDoesNotAdvanceFailedRecordOffset() throws Exception {
        topics();
        try (var admin = admin()) { admin.deleteTopics(List.of(DLT)).all().get(10, TimeUnit.SECONDS); }
        listeners.getListenerContainer("incident-detector").start();
        var bad = kafka.send(TOPIC, "failed-recovery", "missing-dlt-" + UUID.randomUUID()).get(10, TimeUnit.SECONDS);
        // Wait for an actual recovery failure rather than assuming a fixed delay proves it.
        double before = metricsCount("recovery_failed");
        await(() -> metricsCount("recovery_failed") > before);
        assertThat(committed(bad.getRecordMetadata().partition())).isLessThanOrEqualTo(bad.getRecordMetadata().offset());
        topics();
        read(DLT, record -> record.value().startsWith("missing-dlt-")
                && originalOffset(record) == bad.getRecordMetadata().offset());
        await(() -> committed(bad.getRecordMetadata().partition()) > bad.getRecordMetadata().offset());
    }

    @Autowired io.micrometer.core.instrument.MeterRegistry meters;
    private double metricsCount(String outcome) {
        var counter = meters.find("investigator.events").tag("outcome", outcome).counter();
        return counter == null ? 0 : counter.count();
    }

    @Test void realOutboxDeliveryRetainsIdentityAfterUncertainDatabaseAcknowledgment() throws Exception {
        topics();
        clearPending();
        var incident = incident("broker-");
        store.create(new Incident.Key(incident.incidentType(), incident.affectedService(), null), incident);
        var worker = new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false);
        assertThat(worker.dispatchOne()).isTrue();
        var first = read(TOPIC, record -> record.key().equals(incident.incidentId().toString()));
        // Model the crash boundary: Kafka accepted the bytes, but delivery state was not retained.
        jdbc.update("UPDATE incident_app.incident_outbox SET delivered_at = NULL WHERE incident_id = ?", incident.incidentId());
        assertThat(new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false).dispatchOne()).isTrue();
        var second = read(TOPIC, record -> record.key().equals(incident.incidentId().toString()) && record.offset() > first.offset());
        assertThat(second.value()).isEqualTo(first.value());
        assertThat(mapper.readValue(second.value(), DomainEvent.class).entityId()).isEqualTo(incident.incidentId().toString());
    }

    @Test void replayToolPublishesSelectedBytesAndDurableIntakeSuppressesDuplicates() throws Exception {
        topics();
        listeners.getListenerContainer("incident-detector").start();
        var event = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", Instant.now(),
                "replay", "payment-service", "payment", Map.of());
        var sent = kafka.send(DLT, "replay", mapper.writeValueAsString(event)).get(10, TimeUnit.SECONDS).getRecordMetadata();
        var options = new com.aiincidentinvestigator.tools.DeadLetterReplay.Options(
                System.getenv("KAFKA_TEST_BOOTSTRAP"), DLT, sent.partition(), sent.offset(), TOPIC, true);
        try (var consumer = new KafkaConsumer<byte[], byte[]>(Map.of("bootstrap.servers", options.bootstrap(),
                    "enable.auto.commit", false, "key.deserializer", "org.apache.kafka.common.serialization.ByteArrayDeserializer",
                    "value.deserializer", "org.apache.kafka.common.serialization.ByteArrayDeserializer"));
             var producer = new KafkaProducer<byte[], byte[]>(Map.of("bootstrap.servers", options.bootstrap(),
                    "acks", "all", "key.serializer", "org.apache.kafka.common.serialization.ByteArraySerializer",
                    "value.serializer", "org.apache.kafka.common.serialization.ByteArraySerializer"))) {
            var selected = com.aiincidentinvestigator.tools.DeadLetterReplay.select(consumer, options);
            var output = new java.io.PrintStream(new java.io.ByteArrayOutputStream());
            com.aiincidentinvestigator.tools.DeadLetterReplay.replay(selected, options, producer, output);
            com.aiincidentinvestigator.tools.DeadLetterReplay.replay(selected, options, producer, output);
            await(() -> count(event.eventId()) == 1);
        }
    }

    @Test void competingWorkerSkipsLockedNotificationAndRecoversAfterRollback() throws Exception {
        topics(); clearPending();
        var incident = incident("locked-");
        store.create(new Incident.Key(incident.incidentType(), incident.affectedService(), null), incident);
        var locked = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        try (var executor = Executors.newSingleThreadExecutor()) {
            var owner = executor.submit(() -> new TransactionTemplate(manager).executeWithoutResult(status -> {
                jdbc.queryForObject("SELECT event_id FROM incident_app.incident_outbox WHERE incident_id = ? FOR UPDATE",
                        UUID.class, incident.incidentId());
                locked.countDown();
                try { if (!release.await(15, TimeUnit.SECONDS)) throw new IllegalStateException("Lock test timed out"); }
                catch (InterruptedException error) { Thread.currentThread().interrupt(); throw new IllegalStateException(error); }
                status.setRollbackOnly();
            }));
            try {
                assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();
                assertThat(new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false).dispatchOne()).isFalse();
            } finally { release.countDown(); }
            owner.get(10, TimeUnit.SECONDS);
        }
        assertThat(new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false).dispatchOne()).isTrue();
    }

    @Test @EnabledIfEnvironmentVariable(named = "KAFKA_OUTAGE_TEST", matches = "true")
    void brokerOutageRetainsPendingNotification() {
        clearPending();
        var incident = incident("outage-");
        store.create(new Incident.Key(incident.incidentType(), incident.affectedService(), null), incident);
        assertThat(new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false).dispatchOne()).isTrue();
        assertThat(jdbc.queryForObject("SELECT delivered_at IS NULL AND attempts > 0 "
                + "FROM incident_app.incident_outbox WHERE incident_id = ?", Boolean.class, incident.incidentId())).isTrue();
    }

    @Test @EnabledIfEnvironmentVariable(named = "KAFKA_RECOVERY_TEST", matches = "true")
    void brokerRestartDeliversRetainedNotification() throws Exception {
        topics();
        var incidentId = jdbc.queryForObject("SELECT o.incident_id FROM incident_app.incident_outbox o "
                + "JOIN incident_app.incidents i USING (incident_id) WHERE i.affected_service LIKE 'outage-%' "
                + "AND o.delivered_at IS NULL ORDER BY o.sequence_id DESC LIMIT 1", UUID.class);
        jdbc.update("UPDATE incident_app.incident_outbox SET next_attempt_at = CURRENT_TIMESTAMP WHERE incident_id = ?", incidentId);
        assertThat(new OutboxDispatcher(jdbc, manager, kafka, TOPIC, false).dispatchOne()).isTrue();
        assertThat(jdbc.queryForObject("SELECT delivered_at IS NOT NULL FROM incident_app.incident_outbox WHERE incident_id = ?",
                Boolean.class, incidentId)).isTrue();
        read(TOPIC, record -> record.key().equals(incidentId.toString()));
    }

    private Incident incident(String prefix) {
        var now = Instant.now().truncatedTo(java.time.temporal.ChronoUnit.MILLIS);
        return new Incident(UUID.randomUUID(), now, now, null, Incident.Type.HIGH_ERROR_RATE, Incident.Severity.HIGH,
                prefix + UUID.randomUUID(), null, "Integration", "Reliability test", Incident.Status.OPEN, List.of(),
                "integration", Incident.Source.PROMETHEUS);
    }
    private void clearPending() { jdbc.update("UPDATE incident_app.incident_outbox SET delivered_at = CURRENT_TIMESTAMP WHERE delivered_at IS NULL"); }
    private long count(UUID id) { return jdbc.queryForObject("SELECT count(*) FROM incident_app.business_event_inbox WHERE event_id = ?", Long.class, id); }
    private Admin admin() { return Admin.create(Map.of("bootstrap.servers", System.getenv("KAFKA_TEST_BOOTSTRAP"),
            "default.api.timeout.ms", 5000, "request.timeout.ms", 2000)); }
    private void topics() throws Exception {
        try (var admin = admin()) {
            var existing = admin.listTopics().names().get(10, TimeUnit.SECONDS);
            var wanted = List.of(TOPIC, DLT).stream().filter(topic -> !existing.contains(topic))
                    .map(topic -> new NewTopic(topic, 3, (short) 1)).toList();
            if (!wanted.isEmpty()) admin.createTopics(wanted).all().get(10, TimeUnit.SECONDS);
        }
    }
    private long committed(int partition) {
        try (var admin = admin()) {
            var offset = admin.listConsumerGroupOffsets(GROUP).partitionsToOffsetAndMetadata()
                    .get(5, TimeUnit.SECONDS).get(new TopicPartition(TOPIC, partition));
            return offset == null ? -1 : offset.offset();
        } catch (Exception error) { throw new IllegalStateException(error); }
    }
    private static long originalOffset(ConsumerRecord<String, String> record) {
        var header = record.headers().lastHeader(org.springframework.kafka.support.KafkaHeaders.DLT_ORIGINAL_OFFSET);
        return header == null ? -1 : java.nio.ByteBuffer.wrap(header.value()).getLong();
    }
    private ConsumerRecord<String, String> read(String topic, Predicate<ConsumerRecord<String, String>> predicate) {
        try (var consumer = new KafkaConsumer<String, String>(Map.of("bootstrap.servers", System.getenv("KAFKA_TEST_BOOTSTRAP"),
                "group.id", "verify-" + UUID.randomUUID(), "enable.auto.commit", false, "auto.offset.reset", "earliest",
                "key.deserializer", "org.apache.kafka.common.serialization.StringDeserializer",
                "value.deserializer", "org.apache.kafka.common.serialization.StringDeserializer"))) {
            consumer.subscribe(List.of(topic));
            long deadline = System.nanoTime() + Duration.ofSeconds(35).toNanos();
            while (System.nanoTime() < deadline) for (var record : consumer.poll(Duration.ofMillis(250)))
                if (predicate.test(record)) return record;
        }
        throw new AssertionError("Expected record missing from " + topic);
    }
    private static void await(BooleanSupplier condition) throws Exception {
        long deadline = System.nanoTime() + Duration.ofSeconds(40).toNanos();
        while (System.nanoTime() < deadline) {
            if (condition.getAsBoolean()) return;
            Thread.sleep(100);
        }
        throw new AssertionError("Condition did not become true");
    }
}
