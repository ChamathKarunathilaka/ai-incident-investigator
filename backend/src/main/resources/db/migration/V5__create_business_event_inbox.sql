CREATE TABLE incident_app.business_event_inbox (
    event_id UUID PRIMARY KEY,
    event_type VARCHAR(64) NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    topic TEXT NOT NULL,
    partition_id INTEGER NOT NULL,
    offset_id BIGINT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (topic, partition_id, offset_id)
);
CREATE INDEX business_event_window_idx ON incident_app.business_event_inbox (observed_at);
