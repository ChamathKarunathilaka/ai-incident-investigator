package com.aiincidentinvestigator.incidents;

import java.sql.Timestamp;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
@Profile("postgres")
public class PostgresBusinessEventWindow extends BusinessEventWindow {
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final DetectionProperties config;
    private final Clock clock;

    public PostgresBusinessEventWindow(DetectionProperties config, Clock clock,
            JdbcTemplate jdbc, ObjectMapper mapper) {
        super(config, clock);
        this.config = config; this.clock = clock; this.jdbc = jdbc; this.mapper = mapper;
    }

    @Override public void accept(DomainEvent event) {
        throw new IllegalStateException("Durable intake requires Kafka source coordinates");
    }

    @Override public void accept(DomainEvent event, String topic, int partition, long offset) {
        EventEnvelopeValidator.validate(event);
        var now = clock.instant();
        if (type(event) == null || event.timestamp().isAfter(now)
                || !event.timestamp().isAfter(now.minusSeconds(config.windowSeconds()))) return;
        try {
            int inserted = jdbc.update("""
                INSERT INTO incident_app.business_event_inbox
                    (event_id, event_type, observed_at, topic, partition_id, offset_id, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                """, event.eventId(), type(event).name(), Timestamp.from(event.timestamp()),
                    topic, partition, offset, mapper.writeValueAsString(event));
            outcome(inserted == 1 ? ReliabilityMetrics.Outcome.ACCEPTED : ReliabilityMetrics.Outcome.DUPLICATE);
        } catch (JsonProcessingException error) {
            throw new IllegalStateException("Cannot serialize validated event", error);
        }
    }

    @Override public List<DomainEvent> events(Incident.Type type, Instant now) {
        return jdbc.query("""
            SELECT payload FROM incident_app.business_event_inbox
            WHERE event_type = ? AND observed_at > ? AND observed_at <= ?
            ORDER BY observed_at, event_id
            """, (rs, row) -> {
                try { return mapper.readValue(rs.getString(1), DomainEvent.class); }
                catch (JsonProcessingException error) { throw new IllegalStateException("Corrupt inbox event", error); }
            }, type.name(), Timestamp.from(now.minusSeconds(config.windowSeconds())), Timestamp.from(now));
    }
}
