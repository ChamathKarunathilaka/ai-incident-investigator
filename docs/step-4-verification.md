# Step 4 verification

Verified on 2026-09-23 in this Windows workspace with Java 21, Maven 3.9,
Python 3.12 and Docker Desktop Linux containers. Scope is monitoring/data
collection only.

## Automated results

All five simulator/observer Maven package builds passed, including all existing
tests and 16 new monitoring tests. Surefire reports show zero failures, errors
or skipped tests:

| Project | Tests |
| --- | ---: |
| User | 7 |
| Inventory | 13 |
| Payment | 20 |
| Order | 20 |
| Event Observer | 3 |
| Total | 63 |

New suites: MonitoringApiTest in each of the four simulators,
PaymentTimingTest and DownstreamMetricsTest. They exercise Actuator exposure,
actual exported metric names, HTTP status metrics, business counters/timers,
validation exclusions, idempotent inventory operations, downstream failures,
timeout uncertainty, unexpected errors and interruption. A mock clock verifies
payment duration deterministically. Existing API/event tests remain intact;
constructor setup was adjusted where metrics became a dependency.

## Live results

| Check | Result |
| --- | --- |
| Prometheus promtool check config | Passed |
| verify_step4.py | 51 checks passed |
| verify_step3.py --check-outage | 41 checks passed |
| verify_step2.py, with Kafka and Prometheus stopped | 33 checks passed |
| git diff --check | Passed |

Step 4 started five real JVMs and used real Kafka and Prometheus 3.14.0.
All four health and metrics endpoints responded successfully. Prometheus
scraped all four host applications through host.docker.internal and reported
up=1. Fresh scrape timestamps were required before comparing stored PromQL
samples with expected request counts.

Actual HTTP requests covered user creation/validation, successful orders,
inventory exhaustion, forced payment failure, inventory compensation and
idempotent release. Configured latency appeared in HTTP and business timers.
A payment timeout produced REVIEW_REQUIRED and a downstream TIMEOUT count;
the eventual payment success was not mislabeled as failure.
Structured JSON logs retained correlation IDs and included serviceName.
The observer received correlated success, failure, compensation and timeout
events from Kafka.

Step 3 independently read broker records and compared their IDs with observer
receipts. Its outage test confirmed HTTP operation and explicit publication
failure logging while Kafka was unavailable. Step 2 then exercised the original
HTTP workflows with both infrastructure containers stopped.

Local run logs:
- Step 4: C:\Users\User\AppData\Local\Temp\ai-investigator-step4-_30_07zh
- Step 3: C:\Users\User\AppData\Local\Temp\ai-investigator-step3-hwvempxa
- Step 2: C:\Users\User\AppData\Local\Temp\ai-investigator-step2-ueypyyme

These temporary logs are machine-local, not repository fixtures.
Maven reports are under each project's ignored target/surefire-reports directory.

## Files changed

Added:
- docs/monitoring.md and this verification record.
- simulated-services/monitoring/prometheus.yml.
- simulated-services/scripts/verify_step4.py.
- UserMetrics.java, OrderMetrics.java, PaymentMetrics.java and
  InventoryMetrics.java in each service's existing application package.
- MonitoringApiTest.java in each service's existing test package.
- Order's DownstreamMetricsTest.java and Payment's PaymentTimingTest.java.

Modified:
- README.md, docs/README.md, docs/architecture.md and simulated-services/README.md.
- Each of the four simulator README.md, pom.xml and application.properties files.
- simulated-services/docker-compose.yml.
- UserStore.java and User web/CorrelationFilter.java.
- OrderWorkflow.java and DownstreamGateway.java.
- PaymentStore.java and InventoryStore.java.
- Existing InventoryConcurrencyTest.java and SimulationPolicyTest.java for
  constructor injection; UserApiTest.java test method name for accurate wording.

The foundation backend, frontend, Python service, event contract, observer source
and existing Step 2/3 verification scripts are unchanged. No commit was created.

## Limits

Monitoring is optional and pull-based. No detector, alert rules, ML, LLM,
dashboard, database or centralized log collector was implemented.
Correlation/entity IDs belong in logs/events, not metric labels.
Counters reset with JVMs; five-second scrapes can miss short-lived activity.
Prometheus retains samples locally for one day with a 256 MB block retention
limit; this is not a total disk quota. Health/up are not downstream readiness.
The host binding required for Docker scrapes is documented in
[monitoring.md](monitoring.md), alongside complete startup/shutdown commands.

Verification scripts stopped their Java processes. Compose containers/network
were removed without deleting named data volumes.
