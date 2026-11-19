CREATE TABLE incident_app.incident_history (
    incident_id UUID NOT NULL REFERENCES incident_app.incidents(incident_id) ON DELETE CASCADE,
    revision BIGINT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    change_type VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    description TEXT NOT NULL,
    evidence_count INTEGER NOT NULL,
    PRIMARY KEY (incident_id, revision),
    CONSTRAINT incident_history_revision_nonnegative CHECK (revision >= 0),
    CONSTRAINT incident_history_change_valid CHECK (change_type IN ('BASELINE', 'CREATED', 'UPDATED', 'RESOLVED')),
    CONSTRAINT incident_history_status_valid CHECK (status IN ('OPEN', 'RESOLVED')),
    CONSTRAINT incident_history_severity_valid CHECK (severity IN ('MEDIUM', 'HIGH', 'CRITICAL')),
    CONSTRAINT incident_history_evidence_nonnegative CHECK (evidence_count >= 0)
);

-- Preserve the current state of incidents created before history existed.
-- Their prior transitions cannot be reconstructed and are not invented here.
INSERT INTO incident_app.incident_history
    (incident_id, revision, recorded_at, change_type, status, severity, description, evidence_count)
SELECT i.incident_id, i.revision, i.updated_at, 'BASELINE', i.status, i.severity,
       i.description,
       (SELECT COUNT(*)::INTEGER FROM incident_app.incident_evidence e WHERE e.incident_id = i.incident_id)
FROM incident_app.incidents i;
