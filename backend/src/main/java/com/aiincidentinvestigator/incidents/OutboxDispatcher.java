package com.aiincidentinvestigator.incidents;

import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Component
@Profile("postgres")
public class OutboxDispatcher {
    private ReliabilityMetrics metrics;
    @org.springframework.beans.factory.annotation.Autowired
    public void setReliabilityMetrics(ReliabilityMetrics metrics) { this.metrics = metrics; }
    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;
    private final KafkaTemplate<String, String> kafka;
    private final String topic;
    private final boolean enabled;

    public OutboxDispatcher(JdbcTemplate jdbc, PlatformTransactionManager manager,
            KafkaTemplate<String, String> kafka, @Value("${events.topic}") String topic,
            @Value("${events.outbox.enabled:${incident-detection.enabled:true}}") boolean enabled) {
        this.jdbc = jdbc; this.transaction = new TransactionTemplate(manager);
        this.kafka = kafka; this.topic = topic; this.enabled = enabled;
    }

    @Scheduled(fixedDelayString = "${events.outbox.poll-ms:1000}", initialDelayString = "${events.outbox.poll-ms:1000}")
    public void poll() {
        if (!enabled) return;
        for (int i = 0; i < 10 && dispatchOne(); i++) { /* bounded work per poll */ }
    }

    /** Row lock is held through broker acknowledgment; connection loss releases it. */
    public boolean dispatchOne() {
        return Boolean.TRUE.equals(transaction.execute(status -> {
            var rows = jdbc.query("""
                SELECT o.event_id, o.message_key, o.payload FROM incident_app.incident_outbox o
                WHERE o.delivered_at IS NULL AND o.next_attempt_at <= CURRENT_TIMESTAMP
                  AND NOT EXISTS (SELECT 1 FROM incident_app.incident_outbox previous
                      WHERE previous.incident_id = o.incident_id AND previous.delivered_at IS NULL
                        AND previous.sequence_id < o.sequence_id)
                ORDER BY o.sequence_id LIMIT 1 FOR UPDATE OF o SKIP LOCKED
                """, (rs, row) -> new Pending(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3)));
            if (rows.isEmpty()) return false;
            var pending = rows.getFirst();
            try {
                kafka.send(topic, pending.key(), pending.payload()).get(8, TimeUnit.SECONDS);
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException("Outbox delivery interrupted", error);
            } catch (Exception error) {
                if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.UNCONFIRMED);
                jdbc.update("""
                    UPDATE incident_app.incident_outbox SET attempts = attempts + 1,
                        next_attempt_at = CURRENT_TIMESTAMP + interval '5 seconds'
                    WHERE event_id = ?
                    """, pending.id());
                LoggerFactory.getLogger(getClass()).atWarn().addKeyValue("eventId", pending.id())
                        .addKeyValue("errorType", error.getClass().getSimpleName())
                        .log("Outbox delivery unconfirmed; retained for retry");
                return true;
            }
            jdbc.update("""
                UPDATE incident_app.incident_outbox SET delivered_at = CURRENT_TIMESTAMP,
                    attempts = attempts + 1 WHERE event_id = ?
                """, pending.id());
            if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.DELIVERED);
            return true;
        }));
    }

    private record Pending(UUID id, String key, String payload) {}
}
