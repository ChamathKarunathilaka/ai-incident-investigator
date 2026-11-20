package com.aiincidentinvestigator.incidents;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.NoSuchElementException;
import java.util.Optional;
import java.util.UUID;

import org.springframework.context.annotation.Profile;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.aiincidentinvestigator.incidents.Incident.*;

@Repository
@Profile("postgres")
public class PostgresIncidentStore implements IncidentStore {
    @Override public boolean lifecycleEventsEnqueued() { return true; }
    private static final String INCIDENT_COLUMNS = """
        incident_id, detected_at, updated_at, resolved_at, incident_type,
        severity, affected_service, downstream_service, title, description,
        status, correlation_id, source
        """;

    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;

    public PostgresIncidentStore(JdbcTemplate jdbc, PlatformTransactionManager transactionManager) {
        this.jdbc = jdbc;
        this.transaction = new TransactionTemplate(transactionManager);
    }

    @Override
    public List<Incident> list() {
        return jdbc.query("SELECT " + INCIDENT_COLUMNS + " FROM incident_app.incidents "
                + "ORDER BY detected_at, incident_id", (rs, row) -> mapIncident(rs));
    }

    @Override
    public Optional<Incident> find(UUID id) {
        return jdbc.query("SELECT " + INCIDENT_COLUMNS + " FROM incident_app.incidents WHERE incident_id = ?",
                (rs, row) -> mapIncident(rs), id).stream().findFirst();
    }

    @Override
    public Optional<Incident> active(Key key) {
        return jdbc.query("SELECT " + INCIDENT_COLUMNS + " FROM incident_app.incidents "
                + "WHERE status = 'OPEN' AND incident_type = ? AND affected_service = ? "
                + "AND downstream_service IS NOT DISTINCT FROM ?",
                (rs, row) -> mapIncident(rs), key.type().name(), key.service(), key.downstream())
                .stream().findFirst();
    }

    @Override
    public List<IncidentHistoryEntry> history(UUID id) {
        return jdbc.query("""
            SELECT incident_id, revision, recorded_at, change_type, status, severity,
                   description, evidence_count
            FROM incident_app.incident_history WHERE incident_id = ? ORDER BY revision
            """, (rs, row) -> new IncidentHistoryEntry(
                rs.getObject("incident_id", UUID.class), rs.getLong("revision"),
                instant(rs, "recorded_at"),
                IncidentHistoryEntry.ChangeType.valueOf(rs.getString("change_type")),
                Status.valueOf(rs.getString("status")),
                Severity.valueOf(rs.getString("severity")), rs.getString("description"),
                rs.getInt("evidence_count")), id);
    }

    @Override
    public Incident create(Key key, Incident incident) {
        return transaction.execute(status -> {
            var existing = active(key);
            if (existing.isPresent()) return existing.get();

            int inserted = jdbc.update("""
                INSERT INTO incident_app.incidents
                    (incident_id, detected_at, updated_at, resolved_at, incident_type, severity,
                     affected_service, downstream_service, title, description, status,
                     correlation_id, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT DO NOTHING
                """, incident.incidentId(), timestamp(incident.detectedAt()),
                    timestamp(incident.updatedAt()), timestamp(incident.resolvedAt()),
                    incident.incidentType().name(), incident.severity().name(),
                    incident.affectedService(), incident.downstreamService(), incident.title(),
                    incident.description(), incident.status().name(), incident.correlationId(),
                    incident.source().name());
            if (inserted == 0) return active(key).orElseThrow(() ->
                    new IllegalStateException("Incident ID already exists for another detector key"));
            insertEvidence(incident);
            appendHistory(incident, 0, IncidentHistoryEntry.ChangeType.CREATED);
            IncidentOutbox.enqueue(jdbc, incident, 0, "IncidentDetected");
            return incident;
        });
    }

    @Override
    public void update(Incident incident) {
        transaction.executeWithoutResult(status -> {
            int updated = jdbc.update("""
                UPDATE incident_app.incidents SET updated_at = ?, severity = ?, title = ?,
                    description = ?, correlation_id = ?, source = ?, revision = revision + 1
                WHERE incident_id = ? AND status = 'OPEN'
                """, timestamp(incident.updatedAt()), incident.severity().name(),
                    incident.title(), incident.description(), incident.correlationId(),
                    incident.source().name(), incident.incidentId());
            if (updated == 0) throw new IllegalArgumentException("Unknown or resolved incident");
            jdbc.update("DELETE FROM incident_app.incident_evidence WHERE incident_id = ?", incident.incidentId());
            insertEvidence(incident);
            appendHistory(incident, currentRevision(incident.incidentId()),
                    IncidentHistoryEntry.ChangeType.UPDATED);
        });
    }

    @Override
    public Incident resolve(UUID id, Instant now) {
        return transaction.execute(status -> {
            Incident old;
            try {
                old = jdbc.queryForObject("SELECT " + INCIDENT_COLUMNS
                        + " FROM incident_app.incidents WHERE incident_id = ? FOR UPDATE",
                        (rs, row) -> mapIncident(rs), id);
            } catch (EmptyResultDataAccessException error) {
                throw new NoSuchElementException("Unknown incident: " + id);
            }
            if (old.status() == Status.RESOLVED) return old;
            jdbc.update("""
                UPDATE incident_app.incidents
                SET status = 'RESOLVED', updated_at = ?, resolved_at = ?, revision = revision + 1
                WHERE incident_id = ?
                """, timestamp(now), timestamp(now), id);
            var resolved = new Incident(id, old.detectedAt(), now, now, old.incidentType(), old.severity(),
                    old.affectedService(), old.downstreamService(), old.title(), old.description(),
                    Status.RESOLVED, old.evidence(), old.correlationId(), old.source());
            appendHistory(resolved, currentRevision(id), IncidentHistoryEntry.ChangeType.RESOLVED);
            IncidentOutbox.enqueue(jdbc, resolved, currentRevision(id), "IncidentResolved");
            return resolved;
        });
    }

    private long currentRevision(UUID id) {
        return jdbc.queryForObject("SELECT revision FROM incident_app.incidents WHERE incident_id = ?",
                Long.class, id);
    }

    private void appendHistory(Incident incident, long revision, IncidentHistoryEntry.ChangeType changeType) {
        jdbc.update("""
            INSERT INTO incident_app.incident_history
                (incident_id, revision, recorded_at, change_type, status, severity,
                 description, evidence_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, incident.incidentId(), revision, timestamp(incident.updatedAt()),
                changeType.name(), incident.status().name(), incident.severity().name(),
                incident.description(), incident.evidence().size());
    }

    private Incident mapIncident(ResultSet rs) throws SQLException {
        UUID id = rs.getObject("incident_id", UUID.class);
        return new Incident(id, instant(rs, "detected_at"), instant(rs, "updated_at"),
                instant(rs, "resolved_at"), Type.valueOf(rs.getString("incident_type")),
                Severity.valueOf(rs.getString("severity")), rs.getString("affected_service"),
                rs.getString("downstream_service"), rs.getString("title"), rs.getString("description"),
                Status.valueOf(rs.getString("status")), evidence(id), rs.getString("correlation_id"),
                Source.valueOf(rs.getString("source")));
    }

    private List<Evidence> evidence(UUID incidentId) {
        return jdbc.query("""
            SELECT observed_at, signal, value, threshold, window_seconds, details, event_id, correlation_id
            FROM incident_app.incident_evidence WHERE incident_id = ? ORDER BY ordinal
            """, (rs, row) -> new Evidence(instant(rs, "observed_at"), rs.getString("signal"),
                rs.getDouble("value"), rs.getDouble("threshold"), rs.getLong("window_seconds"),
                rs.getString("details"), rs.getObject("event_id", UUID.class),
                rs.getString("correlation_id")), incidentId);
    }

    private void insertEvidence(Incident incident) {
        int ordinal = 0;
        for (Evidence item : incident.evidence()) {
            jdbc.update("""
                INSERT INTO incident_app.incident_evidence
                    (incident_id, ordinal, observed_at, signal, value, threshold,
                     window_seconds, details, event_id, correlation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, incident.incidentId(), ordinal++, timestamp(item.timestamp()), item.signal(),
                    item.value(), item.threshold(), item.windowSeconds(), item.details(),
                    item.eventId(), item.correlationId());
        }
    }

    private static Timestamp timestamp(Instant instant) {
        return instant == null ? null : Timestamp.from(instant);
    }

    private static Instant instant(ResultSet rs, String column) throws SQLException {
        var timestamp = rs.getTimestamp(column);
        return timestamp == null ? null : timestamp.toInstant();
    }
}
