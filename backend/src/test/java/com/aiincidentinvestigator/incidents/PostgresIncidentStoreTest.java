package com.aiincidentinvestigator.incidents;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.PlatformTransactionManager;

import static com.aiincidentinvestigator.incidents.Incident.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest(properties = "incident-detection.enabled=false")
@ActiveProfiles("postgres")
@EnabledIfEnvironmentVariable(named = "POSTGRES_TEST_URL", matches = ".+")
class PostgresIncidentStoreTest {
    private static final Instant NOW = Instant.parse("2026-01-01T12:00:00Z");

    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> System.getenv("POSTGRES_TEST_URL"));
        registry.add("spring.datasource.username", () -> System.getenv("POSTGRES_TEST_USER"));
        registry.add("spring.datasource.password", () -> System.getenv("POSTGRES_TEST_PASSWORD"));
    }

    @Autowired IncidentStore store;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;
    @Autowired com.aiincidentinvestigator.health.ReadinessController readiness;
    @Autowired com.fasterxml.jackson.databind.ObjectMapper mapper;
    @Autowired DetectionProperties detectionProperties;

    @Test void durableWindowSurvivesReconstructionAndDeduplicates() {
        var now = Instant.now().truncatedTo(java.time.temporal.ChronoUnit.MILLIS);
        var clock = java.time.Clock.fixed(now, java.time.ZoneOffset.UTC);
        var event = new DomainEvent(1, UUID.randomUUID(), "PaymentFailed", now,
                "corr", "payment-service", "entity", java.util.Map.of());
        var window = new PostgresBusinessEventWindow(detectionProperties, clock, jdbc, mapper);
        long offset = Math.abs(UUID.randomUUID().getMostSignificantBits());
        window.accept(event, "test-intake", 0, offset);
        window.accept(event, "test-intake", 0, offset + 1);
        var restored = new PostgresBusinessEventWindow(detectionProperties, clock, jdbc, mapper);
        assertThat(restored.events(Type.PAYMENT_FAILURE, now)).contains(event);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM incident_app.business_event_inbox WHERE event_id = ?",
                Long.class, event.eventId())).isEqualTo(1L);
        assertThat(restored.events(Type.PAYMENT_FAILURE, now.plusSeconds(detectionProperties.windowSeconds())))
                .doesNotContain(event);
    }

    @Test
    void savesUpdatesAndResolvesIncidentAcrossStoreInstances() {
        assertThat(readiness.ready().getStatusCode().value()).isEqualTo(200);
        assertThat(readiness.ready().getBody().storage()).isEqualTo("postgres");
        assertThat(store).isInstanceOf(PostgresIncidentStore.class);
        var service = "order-" + UUID.randomUUID();
        var key = new Key(Type.HIGH_ERROR_RATE, service, null);
        var initial = incident(UUID.randomUUID(), service, List.of(evidence("first", 1)));
        assertThat(store.create(key, initial)).isEqualTo(initial);

        var separateInstance = new PostgresIncidentStore(jdbc, transactionManager);
        assertThat(separateInstance.find(initial.incidentId())).contains(initial);
        assertThat(separateInstance.active(key)).contains(initial);
        assertThat(separateInstance.history(initial.incidentId())).extracting(IncidentHistoryEntry::changeType)
                .containsExactly(IncidentHistoryEntry.ChangeType.CREATED);
        assertThat(separateInstance.create(key, incident(UUID.randomUUID(), service, List.of())))
                .isEqualTo(initial);

        var updated = new Incident(initial.incidentId(), NOW, NOW.plusSeconds(10), null,
                Type.HIGH_ERROR_RATE, Severity.CRITICAL, service, null, "Error rate",
                "Updated", Status.OPEN, List.of(evidence("second", 2), evidence("third", 3)),
                "corr", Source.PROMETHEUS);
        store.update(updated);
        assertThat(separateInstance.find(initial.incidentId())).contains(updated);
        assertThat(jdbc.queryForObject("SELECT revision FROM incident_app.incidents WHERE incident_id = ?",
                Long.class, initial.incidentId())).isEqualTo(1L);
        assertThat(separateInstance.history(initial.incidentId())).extracting(IncidentHistoryEntry::changeType)
                .containsExactly(IncidentHistoryEntry.ChangeType.CREATED,
                        IncidentHistoryEntry.ChangeType.UPDATED);

        var resolvedAt = NOW.plusSeconds(20);
        var resolved = store.resolve(initial.incidentId(), resolvedAt);
        assertThat(resolved.status()).isEqualTo(Status.RESOLVED);
        assertThat(resolved.evidence()).containsExactlyElementsOf(updated.evidence());
        assertThat(separateInstance.find(initial.incidentId())).contains(resolved);
        assertThat(separateInstance.history(initial.incidentId())).extracting(IncidentHistoryEntry::changeType)
                .containsExactly(IncidentHistoryEntry.ChangeType.CREATED,
                        IncidentHistoryEntry.ChangeType.UPDATED,
                        IncidentHistoryEntry.ChangeType.RESOLVED);
        assertThat(separateInstance.history(initial.incidentId())).extracting(IncidentHistoryEntry::revision)
                .containsExactly(0L, 1L, 2L);
        assertThat(separateInstance.active(key)).isEmpty();
        assertThat(store.resolve(initial.incidentId(), resolvedAt.plusSeconds(1))).isEqualTo(resolved);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM incident_app.incident_outbox WHERE incident_id = ?",
                Long.class, initial.incidentId())).isEqualTo(2L);
        assertThat(separateInstance.list()).contains(resolved);
        assertThat(store.create(key, incident(UUID.randomUUID(), service, List.of())).status())
                .isEqualTo(Status.OPEN);
    }

    @Test
    void outerTransactionRollbackRemovesIncidentAndOutbox() {
        var service = "rollback-" + UUID.randomUUID();
        var incident = incident(UUID.randomUUID(), service, List.of());
        var transaction = new org.springframework.transaction.support.TransactionTemplate(transactionManager);
        assertThatThrownBy(() -> transaction.executeWithoutResult(status -> {
            store.create(new Key(Type.HIGH_ERROR_RATE, service, null), incident);
            assertThat(jdbc.queryForObject("SELECT count(*) FROM incident_app.incident_outbox WHERE incident_id = ?",
                    Long.class, incident.incidentId())).isEqualTo(1L);
            throw new IllegalStateException("Simulated failure before commit");
        })).isInstanceOf(IllegalStateException.class);
        assertThat(store.find(incident.incidentId())).isEmpty();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM incident_app.incident_outbox WHERE incident_id = ?",
                Long.class, incident.incidentId())).isZero();
    }

    @Test
    @SuppressWarnings("unchecked")
    void outboxRetriesSamePayloadAfterWorkerReconstruction() {
        // Isolated test database: previous tests may have left pending notifications.
        jdbc.update("UPDATE incident_app.incident_outbox SET delivered_at = CURRENT_TIMESTAMP WHERE delivered_at IS NULL");
        var incident = incident(UUID.randomUUID(), "dispatch-" + UUID.randomUUID(), List.of());
        store.create(new Key(Type.HIGH_ERROR_RATE, incident.affectedService(), null), incident);
        org.springframework.kafka.core.KafkaTemplate<String, String> kafka = org.mockito.Mockito.mock(
                org.springframework.kafka.core.KafkaTemplate.class);
        org.mockito.Mockito.when(kafka.send(org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyString(), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(java.util.concurrent.CompletableFuture.failedFuture(new IllegalStateException("offline")));
        var worker = new OutboxDispatcher(jdbc, transactionManager, kafka, "incident-events", false);
        assertThat(worker.dispatchOne()).isTrue();
        assertThat(jdbc.queryForObject("SELECT attempts FROM incident_app.incident_outbox WHERE incident_id = ?",
                Integer.class, incident.incidentId())).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT delivered_at IS NULL FROM incident_app.incident_outbox WHERE incident_id = ?",
                Boolean.class, incident.incidentId())).isTrue();
        jdbc.update("UPDATE incident_app.incident_outbox SET next_attempt_at = CURRENT_TIMESTAMP WHERE incident_id = ?",
                incident.incidentId());
        org.mockito.Mockito.when(kafka.send(org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyString(), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(java.util.concurrent.CompletableFuture.completedFuture(null));
        assertThat(new OutboxDispatcher(jdbc, transactionManager, kafka, "incident-events", false).dispatchOne()).isTrue();
        var payload = org.mockito.ArgumentCaptor.forClass(String.class);
        org.mockito.Mockito.verify(kafka, org.mockito.Mockito.times(2)).send(
                org.mockito.ArgumentMatchers.eq("incident-events"), org.mockito.ArgumentMatchers.anyString(), payload.capture());
        assertThat(payload.getAllValues().get(0)).isEqualTo(payload.getAllValues().get(1));
        assertThat(jdbc.queryForObject("SELECT delivered_at IS NOT NULL FROM incident_app.incident_outbox WHERE incident_id = ?",
                Boolean.class, incident.incidentId())).isTrue();
    }

    @Test
    @SuppressWarnings("unchecked")
    void laterLifecycleTransitionCannotOvertakeEarlierPendingEvent() {
        jdbc.update("UPDATE incident_app.incident_outbox SET delivered_at = CURRENT_TIMESTAMP WHERE delivered_at IS NULL");
        var incident = incident(UUID.randomUUID(), "ordered-" + UUID.randomUUID(), List.of());
        store.create(new Key(Type.HIGH_ERROR_RATE, incident.affectedService(), null), incident);
        store.resolve(incident.incidentId(), NOW.plusSeconds(1));
        jdbc.update("UPDATE incident_app.incident_outbox SET next_attempt_at = CURRENT_TIMESTAMP + interval '1 hour' "
                + "WHERE incident_id = ? AND event_type = 'IncidentDetected'", incident.incidentId());
        org.springframework.kafka.core.KafkaTemplate<String, String> kafka = org.mockito.Mockito.mock(
                org.springframework.kafka.core.KafkaTemplate.class);
        var worker = new OutboxDispatcher(jdbc, transactionManager, kafka, "incident-events", false);
        assertThat(worker.dispatchOne()).isFalse();
        org.mockito.Mockito.verifyNoInteractions(kafka);
        jdbc.update("UPDATE incident_app.incident_outbox SET next_attempt_at = CURRENT_TIMESTAMP WHERE incident_id = ?",
                incident.incidentId());
        org.mockito.Mockito.when(kafka.send(org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyString(), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(java.util.concurrent.CompletableFuture.completedFuture(null));
        assertThat(worker.dispatchOne()).isTrue();
        assertThat(worker.dispatchOne()).isTrue();
        var payload = org.mockito.ArgumentCaptor.forClass(String.class);
        org.mockito.Mockito.verify(kafka, org.mockito.Mockito.times(2)).send(
                org.mockito.ArgumentMatchers.eq("incident-events"), org.mockito.ArgumentMatchers.eq(incident.incidentId().toString()),
                payload.capture());
        assertThat(payload.getAllValues().getFirst()).contains("IncidentDetected");
        assertThat(payload.getAllValues().getLast()).contains("IncidentResolved");
    }

    @Test
    void failedEvidenceInsertRollsBackIncident() {
        var service = "payment-" + UUID.randomUUID();
        var invalid = incident(UUID.randomUUID(), service, List.of(new Evidence(
                NOW, "error_rate", 1, 0.5, 0, "invalid window", null, null)));
        var key = new Key(Type.HIGH_ERROR_RATE, service, null);

        assertThatThrownBy(() -> store.create(key, invalid))
                .isInstanceOf(DataIntegrityViolationException.class);
        assertThat(store.find(invalid.incidentId())).isEmpty();
        assertThat(store.active(key)).isEmpty();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM incident_app.incident_outbox WHERE incident_id = ?",
                Long.class, invalid.incidentId())).isZero();
    }

    private static Incident incident(UUID id, String service, List<Evidence> evidence) {
        return new Incident(id, NOW, NOW, null, Type.HIGH_ERROR_RATE, Severity.HIGH,
                service, null, "Error rate", "Initial", Status.OPEN, evidence,
                "corr", Source.PROMETHEUS);
    }

    private static Evidence evidence(String signal, double value) {
        return new Evidence(NOW, signal, value, 0.5, 60, "Observed", UUID.randomUUID(), "corr");
    }
}
