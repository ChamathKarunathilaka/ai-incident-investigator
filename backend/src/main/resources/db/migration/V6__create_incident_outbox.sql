CREATE TABLE incident_app.incident_outbox (
    event_id UUID PRIMARY KEY,
    sequence_id BIGSERIAL UNIQUE NOT NULL,
    incident_id UUID NOT NULL REFERENCES incident_app.incidents(incident_id),
    revision BIGINT NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    message_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    attempts INTEGER NOT NULL DEFAULT 0,
    delivered_at TIMESTAMPTZ,
    UNIQUE (incident_id, revision, event_type)
);
CREATE INDEX incident_outbox_pending_idx ON incident_app.incident_outbox (next_attempt_at, sequence_id)
    WHERE delivered_at IS NULL;
