-- Keep the current incident snapshot and its ordered evidence in separate tables.
-- Flyway creates incident_app before running this migration and stores its own
-- schema history there. The partial unique index enforces one open incident
-- per detector key even when downstream_service is NULL.
CREATE TABLE incident_app.incidents (
    incident_id UUID PRIMARY KEY,
    detected_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ,
    incident_type VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    affected_service VARCHAR(128) NOT NULL,
    downstream_service VARCHAR(128),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status VARCHAR(16) NOT NULL,
    correlation_id VARCHAR(128),
    source VARCHAR(16) NOT NULL,
    revision BIGINT NOT NULL DEFAULT 0,
    CONSTRAINT incident_type_valid CHECK (incident_type IN (
        'SERVICE_UNAVAILABLE', 'HIGH_ERROR_RATE', 'HIGH_LATENCY',
        'PAYMENT_FAILURE', 'INVENTORY_FAILURE', 'ORDER_FAILURE',
        'DOWNSTREAM_FAILURE')),
    CONSTRAINT severity_valid CHECK (severity IN ('MEDIUM', 'HIGH', 'CRITICAL')),
    CONSTRAINT status_valid CHECK (status IN ('OPEN', 'RESOLVED')),
    CONSTRAINT source_valid CHECK (source IN ('PROMETHEUS', 'KAFKA')),
    CONSTRAINT affected_service_nonblank CHECK (BTRIM(affected_service) <> ''),
    CONSTRAINT downstream_service_nonblank CHECK (
        downstream_service IS NULL OR BTRIM(downstream_service) <> ''),
    CONSTRAINT incident_time_order CHECK (updated_at >= detected_at),
    CONSTRAINT incident_resolution_consistent CHECK (
        (status = 'OPEN' AND resolved_at IS NULL) OR
        (status = 'RESOLVED' AND resolved_at IS NOT NULL
            AND resolved_at >= detected_at AND updated_at >= resolved_at)),
    CONSTRAINT revision_nonnegative CHECK (revision >= 0)
);

CREATE UNIQUE INDEX one_open_incident_per_key
    ON incident_app.incidents (
        incident_type, affected_service, COALESCE(downstream_service, ''))
    WHERE status = 'OPEN';

CREATE INDEX incidents_detected_at_idx
    ON incident_app.incidents (detected_at DESC, incident_id DESC);

CREATE INDEX incidents_status_detected_at_idx
    ON incident_app.incidents (status, detected_at DESC);

CREATE TABLE incident_app.incident_evidence (
    incident_id UUID NOT NULL REFERENCES incident_app.incidents(incident_id)
        ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    signal TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    threshold DOUBLE PRECISION NOT NULL,
    window_seconds BIGINT NOT NULL,
    details TEXT NOT NULL,
    event_id UUID,
    correlation_id VARCHAR(128),
    PRIMARY KEY (incident_id, ordinal),
    CONSTRAINT evidence_ordinal_nonnegative CHECK (ordinal >= 0),
    CONSTRAINT evidence_window_positive CHECK (window_seconds > 0),
    CONSTRAINT evidence_signal_nonblank CHECK (BTRIM(signal) <> '')
);

CREATE INDEX incident_evidence_event_id_idx
    ON incident_app.incident_evidence (event_id)
    WHERE event_id IS NOT NULL;
