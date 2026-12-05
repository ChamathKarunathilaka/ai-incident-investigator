# Project documentation

[Day 2 reliability](day-2-reliability.md) documents durable intake, retries,
dead-letter recovery, lifecycle ordering, observability and real-broker tests.

[Day 1 persistence](day-1-persistence.md) documents the database schema,
delivered improvements, verification results, backup/recovery, and limitations.

The root README is the source of truth for the architecture and ten-step roadmap.
[Architecture decisions](architecture.md) explain the foundations, simulator boundaries and the Kafka, Step 4 telemetry, Step 5 incident-detection, Step 6 ML root-cause, Step 7 AI investigation, Step 8 dashboard and Step 9 Docker/CI-CD architecture.

[Step 2 verification](step-2-verification.md) records the automated and live HTTP checks.

[Event contract](events.md) defines the Step 3 envelope and delivery semantics.
[Step 3 verification](step-3-verification.md) records broker, consumer and regression results.

[Monitoring guide](monitoring.md) documents metrics, logs, Prometheus and manual commands.
[Step 4 verification](step-4-verification.md) records monitoring and regression results.

[Incident detection guide](incident-detection.md) documents Step 5's detection rules, configuration, deduplication, storage, API and Kafka integration.

[ML root-cause guide](ml-root-cause.md) documents Step 6's feature schema, live dataset generation, training/evaluation, model artifact, prediction API and results.

[AI investigation guide](ai-investigation.md) documents Step 7's agent architecture, evidence/tool layer, LLM provider abstraction, investigation schema, prompt-injection defense, failure handling, API and results.

The [dashboard's own README](../frontend/README.md) documents Step 8's frontend architecture, environment variables and how to run/build/test it; [architecture decisions](architecture.md#step-8-react-incident-dashboard) covers the CORS changes and the new AI-service convenience endpoint it uses.

[Docker/CI-CD guide](docker-ci-cd.md) documents Step 9's Dockerfiles, the `full-stack` Compose profile, container networking/healthchecks, observability additions, the GitHub Actions pipeline, and known limitations.
[Step 9 verification](step-9-verification.md) records the actual containerized-stack and regression results.

[Final verification and fault scenarios](step-10-verification.md) distinguishes implementation, local tests, live results and release gates.
[CV and interview notes](cv-project-description.md) provides evidence-based project explanations and limitations.
