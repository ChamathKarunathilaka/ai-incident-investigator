package com.aiincidentinvestigator.health;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ReadinessController {
    private final ObjectProvider<JdbcTemplate> database;

    public ReadinessController(ObjectProvider<JdbcTemplate> database) {
        this.database = database;
    }

    @GetMapping("/api/ready")
    public ResponseEntity<ReadinessResponse> ready() {
        var jdbc = database.getIfAvailable();
        if (jdbc == null) return ResponseEntity.ok(new ReadinessResponse("UP", "memory"));
        try {
            // LIMIT 0 checks schema availability without scanning stored data.
            jdbc.execute("SELECT 1 FROM incident_app.incidents, incident_app.incident_evidence, "
                    + "incident_app.incident_history, incident_app.investigation_results, "
                    + "incident_app.prediction_snapshots, incident_app.business_event_inbox, "
                    + "incident_app.incident_outbox LIMIT 0");
            return ResponseEntity.ok(new ReadinessResponse("UP", "postgres"));
        } catch (RuntimeException error) {
            // Do not expose connection strings, credentials, or driver error text.
            return ResponseEntity.status(503).body(new ReadinessResponse("DOWN", "postgres"));
        }
    }

    public record ReadinessResponse(String status, String storage) {}
}
