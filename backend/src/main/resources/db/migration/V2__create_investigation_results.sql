CREATE TABLE incident_app.investigation_results (
    investigation_id UUID PRIMARY KEY,
    incident_id UUID NOT NULL REFERENCES incident_app.incidents(incident_id),
    created_at TIMESTAMPTZ NOT NULL,
    generated_by VARCHAR(16) NOT NULL,
    provider VARCHAR(64) NOT NULL,
    model_name VARCHAR(128),
    result JSONB NOT NULL,
    CONSTRAINT investigation_generator_valid CHECK (generated_by IN ('llm', 'fallback')),
    CONSTRAINT investigation_result_object CHECK (jsonb_typeof(result) = 'object')
);

CREATE INDEX investigation_results_incident_created_idx
    ON incident_app.investigation_results (incident_id, created_at DESC);
