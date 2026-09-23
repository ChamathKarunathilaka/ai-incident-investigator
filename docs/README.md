# Project documentation

The root README is the source of truth for the architecture and ten-step roadmap.
[Architecture decisions](architecture.md) explain the foundations, simulator boundaries and the Kafka, Step 4 telemetry, Step 5 incident-detection, Step 6 ML root-cause, Step 7 AI investigation and Step 8 dashboard architecture.

[Step 2 verification](step-2-verification.md) records the automated and live HTTP checks.

[Event contract](events.md) defines the Step 3 envelope and delivery semantics.
[Step 3 verification](step-3-verification.md) records broker, consumer and regression results.

[Monitoring guide](monitoring.md) documents metrics, logs, Prometheus and manual commands.
[Step 4 verification](step-4-verification.md) records monitoring and regression results.

[Incident detection guide](incident-detection.md) documents Step 5's detection rules, configuration, deduplication, storage, API and Kafka integration.

[ML root-cause guide](ml-root-cause.md) documents Step 6's feature schema, live dataset generation, training/evaluation, model artifact, prediction API and results.

[AI investigation guide](ai-investigation.md) documents Step 7's agent architecture, evidence/tool layer, LLM provider abstraction, investigation schema, prompt-injection defense, failure handling, API and results.

The [dashboard's own README](../frontend/README.md) documents Step 8's frontend architecture, environment variables and how to run/build/test it; [architecture decisions](architecture.md#step-8-react-incident-dashboard) covers the CORS changes and the new AI-service convenience endpoint it uses.
