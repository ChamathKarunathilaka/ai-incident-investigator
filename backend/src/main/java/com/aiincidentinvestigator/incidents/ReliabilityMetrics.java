package com.aiincidentinvestigator.incidents;

import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class ReliabilityMetrics {
    public enum Outcome { ACCEPTED, DUPLICATE, REJECTED, PROCESSING_FAILED, DELIVERED, UNCONFIRMED, RECOVERED, RECOVERY_FAILED }
    private final MeterRegistry registry;
    private final ObjectProvider<JdbcTemplate> database;

    public ReliabilityMetrics(MeterRegistry registry, ObjectProvider<JdbcTemplate> database) {
        this.registry = registry; this.database = database;
        Gauge.builder("investigator.outbox.pending", this, metrics -> metrics.query(
                "SELECT count(*)::double precision FROM incident_app.incident_outbox WHERE delivered_at IS NULL"))
                .register(registry);
        Gauge.builder("investigator.outbox.oldest.seconds", this, metrics -> metrics.query("""
            SELECT COALESCE(GREATEST(0, EXTRACT(EPOCH FROM CURRENT_TIMESTAMP - MIN(created_at))), 0)::double precision
            FROM incident_app.incident_outbox WHERE delivered_at IS NULL
            """)).register(registry);
    }

    public void record(Outcome outcome) {
        registry.counter("investigator.events", "outcome", outcome.name().toLowerCase(java.util.Locale.ROOT)).increment();
    }

    private double query(String sql) {
        var jdbc = database.getIfAvailable();
        if (jdbc == null) return 0;
        try { return jdbc.queryForObject(sql, Double.class); }
        catch (RuntimeException error) { return Double.NaN; }
    }
}
