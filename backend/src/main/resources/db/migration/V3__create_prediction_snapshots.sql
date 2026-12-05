CREATE TABLE incident_app.prediction_snapshots (
    prediction_id UUID PRIMARY KEY,
    incident_id UUID NOT NULL REFERENCES incident_app.incidents(incident_id),
    created_at TIMESTAMPTZ NOT NULL,
    model_version VARCHAR(128) NOT NULL,
    features JSONB NOT NULL,
    result JSONB NOT NULL,
    CONSTRAINT prediction_features_object CHECK (jsonb_typeof(features) = 'object'),
    CONSTRAINT prediction_result_object CHECK (jsonb_typeof(result) = 'object')
);

CREATE INDEX prediction_snapshots_incident_created_idx
    ON incident_app.prediction_snapshots (incident_id, created_at DESC);
