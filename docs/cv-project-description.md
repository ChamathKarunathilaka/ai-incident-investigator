# AI Incident Investigator: CV and interview notes

## One-line description

A local distributed-systems portfolio project that detects simulated service
incidents from Kafka and Prometheus, ranks root causes with a RandomForest,
and presents evidence-grounded investigations in React.

## CV bullet alternatives

- Built a Java/Python/React incident investigation platform with four simulated
  services, Kafka event evidence, Prometheus metrics and rule-based incident detection.
- Implemented a scikit-learn root-cause baseline and a structured AI investigation
  service with evidence categories, provider abstraction and a deterministic fallback.
- Containerized eight applications with Docker Compose and added automated Java,
  Python and frontend tests, image builds and configuration checks in GitHub Actions.

Use only results recorded in [final verification](step-10-verification.md).
Do not describe the project as production deployed, benchmarked at scale, or
verified on GitHub runners unless a corresponding run exists.

## Stack and architecture

Java 21, Spring Boot, Maven, React, TypeScript, Vite, Python, FastAPI,
scikit-learn, pandas, Kafka KRaft, Prometheus, Micrometer, Actuator, Docker,
Docker Compose, nginx, GitHub Actions, JUnit, pytest and Vitest.

Eight applications: backend, AI service, frontend, four simulators and Event
Observer. Kafka and Prometheus bring the long-running container count to ten;
the topic initializer is a separate short-lived container. Java and Python
containers run as unprivileged users. nginx has a root master and unprivileged
workers; do not claim every process is rootless.

React calls Java incident APIs and Python prediction/investigation APIs directly.
Java does not orchestrate Python investigations. PostgreSQL, cloud deployment,
authentication and automatic remediation are not implemented.

## How it works

1. An order synchronously reserves inventory and requests payment over HTTP.
2. Order, Inventory and Payment publish versioned Kafka events. User Service
   has HTTP APIs and metrics but is not an event publisher.
3. Prometheus scrapes the four simulators. Java evaluates metric thresholds and
   rolling Kafka event windows, stores incidents in memory and publishes lifecycle events.
4. Python gathers an incident's evidence and live telemetry, computes ML features
   and predicts ranked root-cause services.
5. The investigation service builds a structured report with an optional LLM,
   or a clearly labeled deterministic fallback. React displays the results.
6. Recovery resolves the incident. A later recurrence receives a new incident ID.

## Engineering decisions

- Preserve synchronous HTTP business outcomes; Kafka supplies asynchronous evidence.
- Use deterministic detection rules separately from probabilistic ML hypotheses.
- Deduplicate by `(incidentType, affectedService, downstreamService)` with one
  active ID per key. Resolved history is retained until the backend restarts.
- Bound downstream timeouts. An uncertain payment outcome requires manual review;
  the project does not pretend that timing out cancels or reverses a payment.
- Use correlation IDs in logs/events, not as unbounded metric labels.
- Keep independent services and simple provider interfaces; avoid unnecessary
  databases, agent frameworks and deployment infrastructure.

## ML explanation

RandomForest is a practical baseline for a small tabular dataset with nonlinear
interactions. This is a design rationale, not a measured comparison against every
algorithm. The pipeline uses one-hot encoding and 200 trees with depth limited
to 8, balanced class weights and random seed 42.

There are 24 inputs: three categorical incident/service fields and 21 numeric
features describing availability, request counts, 5xx fractions, mean latencies,
Kafka failure counts and downstream failure counts. Labels come from known
injected faults in real simulator runs, not from an LLM.

The saved dataset has 96 rows. A stratified 75/25 row split used 72 training and
24 test rows; the recorded baseline accuracy and macro F1 were 1.00. Preprocessing
is fitted on training data, and the target column is excluded from inputs.
However, nearby snapshots from the same fault run can appear on both sides of
the split. Independent-run and temporal evaluation have not been implemented.
The small, separable scenarios and possible correlated-sample leakage make 1.00
unsuitable as a production performance claim. The deployed artifact was refitted
on all 96 rows; the reported holdout score belongs to the evaluation pipeline.

## AI explanation

The evidence collector reads incident/evidence APIs and Prometheus and obtains
the ML prediction. Correlation-matched events from other backend incidents fill
related failure counts, with event-ID deduplication and timestamp bounds. This
is limited by backend evidence retention and is not a live Kafka consumer. Provider abstraction supports an OpenAI-compatible HTTP
provider, a no-key provider and a deterministic fake provider for tests.
Structured responses are schema-validated. Observations, ML predictions,
inferences and missing evidence have distinct meanings; the root-cause field
is a hypothesis, not causal proof.

Prompts treat telemetry text as untrusted data, constrain output and require
evidence separation. Tests exercise malicious evidence and invalid output.
These are defenses, not proof that arbitrary prompt injection is impossible.
Missing credentials, provider failures or invalid output trigger an explicit
`generated_by: fallback` report. A fake-provider run tests response handling;
it does not demonstrate a real model's reasoning quality.

## Kafka, Docker, CI and observability

Kafka provides a shared asynchronous event log alongside the HTTP workflow.
Publication is best effort: there is no transactional outbox or exactly-once
business guarantee. Event IDs and correlation IDs support deduplication and
traceability. Event Observer validates and logs events; it is not the detector.

Docker packages consistent runtimes. Compose supplies service-name networking,
startup health conditions and local orchestration. Health endpoints mainly prove
liveness; actual traffic and telemetry checks are still necessary.

GitHub Actions defines tests, frontend type checking/build, eight image builds
and Compose validation. It does not publish images or deploy the project.
This is CI and deployment preparation, not an implemented continuous deployment
pipeline. Local commands passing do not prove a GitHub workflow run passed.

Prometheus pulls Actuator/Micrometer counters and timers every five seconds.
Java uses windowed rates and durations; Kafka supplies individual business events.
Structured logs help manual diagnosis. There is no centralized log ingestion,
distributed tracing backend or automated remediation.

## Testing strategy and limitations

JUnit tests cover simulator behavior, detection rules and APIs. pytest covers
ML, evidence collection, provider failures, fallback and API contracts. Vitest
checks frontend states with mocked HTTP. The Step 10 script exercises real
HTTP, Kafka, Prometheus, detection, prediction, investigation and recovery in
containers, with correlated requests and bounded polling. API checks do not
prove browser pixels or accessibility. See the verification report for exact
counts, failures, reruns and outstanding release gates.

Other limitations: volatile business/incident/investigation stores, small ML
dataset, uncalibrated probabilities, no authentication, no high availability,
single broker, best-effort event delivery, no production load benchmark and
no verified paid-provider run. Resource pressure can affect timing; a failure
must be investigated before calling it environmental.

## Interview questions

| Question | Concise answer |
| --- | --- |
| Why Kafka if HTTP exists? | HTTP executes the order; Kafka records asynchronous business evidence for independent consumers. |
| Why RandomForest? | It is a simple reproducible tabular baseline that handles nonlinear feature interactions. No claim of universal superiority. |
| How do you prevent ML leakage? | Exclude the target and fit preprocessing on training data. Current row splitting still risks correlated-run leakage; grouped/temporal splits are needed next. |
| Why is 1.00 accuracy suspicious? | Only 24 held-out rows from clean controlled scenarios, potentially related to training snapshots; it says little about production generalization. |
| How does incident deduplication work? | One active incident per type/service/dependency key; repeated evaluations update it, recovery resolves it, recurrence creates a new ID. |
| How does the agent handle malicious evidence? | Treat evidence as untrusted, separate instructions from data, validate structured output and fall back on invalid responses. This reduces risk, not eliminates it. |
| What happens when the LLM is unavailable? | A deterministic evidence-only report is returned and labeled fallback. |
| Why an LLM after ML? | ML ranks services; the optional LLM summarizes evidence, uncertainty and next checks. It does not replace detection or establish causality. |
| What does Docker solve? | Repeatable packaging and local networking across different runtime stacks. It does not supply production reliability automatically. |
| What does CI/CD do here? | CI runs tests/builds/config validation. Registry publication and automatic deployment are absent. |
| How does Prometheus work here? | It scrapes four services; the detector queries rolling availability, error, latency and downstream metrics. |
| How would you scale it? | First measure bottlenecks; then design durable state, partitioned ownership, consumer groups and backpressure with explicit consistency semantics. None is claimed implemented. |
| What would change for production? | Authentication, durable storage/outbox, secrets management, resilient telemetry, independent ML evaluation, secure provider handling, capacity tests and operational runbooks. |
