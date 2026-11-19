package com.aiincidentinvestigator.incidents;

import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.UUID;

import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest(properties = "incident-detection.enabled=false")
@ActiveProfiles("postgres")
@EnabledIfEnvironmentVariable(named = "POSTGRES_TEST_URL", matches = ".+")
class IncidentSchemaMigrationTest {
    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> System.getenv("POSTGRES_TEST_URL"));
        registry.add("spring.datasource.username", () -> System.getenv("POSTGRES_TEST_USER"));
        registry.add("spring.datasource.password", () -> System.getenv("POSTGRES_TEST_PASSWORD"));
    }

    @Autowired Flyway flyway;

    @Test
    void migrationCreatesSchemaAndEnforcesIncidentIntegrity() throws Exception {
        assertThat(flyway.info().current().getVersion().getVersion()).isEqualTo("4");
        assertThat(flyway.migrate().migrationsExecuted).isZero();

        var url = System.getenv("POSTGRES_TEST_URL");
        var user = System.getenv("POSTGRES_TEST_USER");
        var password = System.getenv("POSTGRES_TEST_PASSWORD");
        var incidentId = UUID.randomUUID();
        var evidenceEventId = UUID.randomUUID();
        try (var connection = DriverManager.getConnection(url, user, password)) {
            connection.setAutoCommit(false);
            try (var statement = connection.createStatement()) {
                statement.executeUpdate("""
                    INSERT INTO incident_app.incidents
                        (incident_id, detected_at, updated_at, incident_type, severity,
                         affected_service, title, description, status, source)
                    VALUES ('%s', now(), now(), 'HIGH_ERROR_RATE', 'HIGH',
                            'order-service', 'Error rate', 'Test incident', 'OPEN', 'PROMETHEUS')
                    """.formatted(incidentId));
                statement.executeUpdate("""
                    INSERT INTO incident_app.incident_evidence
                        (incident_id, ordinal, observed_at, signal, value, threshold,
                         window_seconds, details, event_id)
                    VALUES ('%s', 0, now(), 'error_rate', 0.5, 0.2, 60, 'Test evidence', '%s')
                    """.formatted(incidentId, evidenceEventId));
                try (var result = statement.executeQuery("""
                    SELECT e.event_id, i.status
                    FROM incident_app.incident_evidence e
                    JOIN incident_app.incidents i USING (incident_id)
                    WHERE e.incident_id = '%s' AND e.ordinal = 0
                    """.formatted(incidentId))) {
                    assertThat(result.next()).isTrue();
                    assertThat(result.getObject("event_id", UUID.class)).isEqualTo(evidenceEventId);
                    assertThat(result.getString("status")).isEqualTo("OPEN");
                }

                var savepoint = connection.setSavepoint();
                assertThatThrownBy(() -> statement.executeUpdate("""
                    INSERT INTO incident_app.incidents
                        (incident_id, detected_at, updated_at, incident_type, severity,
                         affected_service, title, description, status, source)
                    VALUES ('%s', now(), now(), 'HIGH_ERROR_RATE', 'HIGH',
                            'order-service', 'Duplicate', 'Test incident', 'OPEN', 'PROMETHEUS')
                    """.formatted(UUID.randomUUID())))
                    .isInstanceOf(SQLException.class)
                    .extracting(error -> ((SQLException) error).getSQLState())
                    .isEqualTo("23505");
                connection.rollback(savepoint);
            } finally {
                connection.rollback();
            }
        }
    }
}
