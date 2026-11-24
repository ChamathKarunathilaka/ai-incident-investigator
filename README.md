# AI Incident Investigator

A project for Software Engineering and AI/ML: build a
platform that gathers evidence from simulated microservices, detects incidents,
predicts probable causes with ML, and uses an LLM to write evidence-based reports.

**Current state: the original ten steps, Day 1 persistence, and Day 2 Kafka reliability are implemented.**
See [Day 1 persistence](docs/day-1-persistence.md) and
[Day 2 reliability](docs/day-2-reliability.md) for current architecture, tests,
delivery guarantees and limitations. The [original final verification](docs/step-10-verification.md)
is a historical baseline; real browser pixels, a paid LLM run and production
load testing remain separate verification tasks. New remote CI results must
be checked for the corresponding commit.
The Java backend runs a deterministic, rule-based incident detection engine
(Step 5): it polls Prometheus and consumes the `incident-events` Kafka topic,
deduplicates active faults, exposes `/api/incidents`, and publishes
`IncidentDetected`/`IncidentResolved` back onto Kafka. The Python AI service
adds a classical ML baseline (Step 6, scikit-learn `RandomForestClassifier`)
that predicts an incident's likely root-cause service, and an LLM-backed
investigation agent (Step 7) that gathers that incident's evidence plus the
Step 6 prediction, asks a configured LLM to produce a structured,
evidence-cited investigation under strict fact/inference separation rules,
and falls back to a deterministic evidence-only report when no LLM is
configured or the call/response fails. The React frontend (Step 8) is a
real incident investigation dashboard - list/filter/select incidents, see
their Step 5 evidence, Step 6 root-cause probabilities and a Step 7
investigation on demand - calling the real backend and AI service APIs, not
mock data. Step 9 adds Dockerfiles for all eight applications, a
`full-stack` Docker Compose profile that runs the entire system as
containers on one network (container-to-container calls use Docker service
names, never `localhost`), and a GitHub Actions CI pipeline (Java/Python/
frontend tests, Docker builds, Compose validation) - without changing any
existing host-process workflow or API. The four simulators still expose
HTTP/JVM and business metrics through Actuator, and the existing HTTP
workflow, Kafka events, Event Observer and correlation IDs remain intact.

See the [Docker/CI-CD guide](docs/docker-ci-cd.md) for the container
architecture, Compose services, healthchecks and CI pipeline, the [dashboard
guide](docs/architecture.md#step-8-react-incident-dashboard) for the
frontend architecture and how to run it, the [AI investigation
guide](docs/ai-investigation.md) for the agent architecture, evidence/tool
layer, prompt design, prompt-injection defense and API, the [ML root-cause
guide](docs/ml-root-cause.md) for the feature schema, training pipeline, API
and results, the [incident detection guide](docs/incident-detection.md) for
rules, thresholds, deduplication and the API, the [monitoring
guide](docs/monitoring.md) for commands, metrics and limits, [simulator
guide](simulated-services/README.md) for APIs, and [event
contract](docs/events.md) for delivery semantics. PostgreSQL persistence is
optional and implemented; cloud deployment remains future work.

## Goals

- Practice understandable service boundaries, HTTP APIs, and event-driven systems.
- Build reproducible simulated incidents and an evidence trail.
- Evaluate ML predictions rather than inventing confidence scores.
- Ground LLM reports in collected evidence and state uncertainty.
- Add automated tests, observability, and delivery tooling as the system grows.

## Current components

| Component | Location | Implemented behavior | Default URL |
| --- | --- | --- | --- |
| Java backend | backend/ | GET /api/health, incident detection engine, GET /api/incidents | http://127.0.0.1:8081/api/health |
| React frontend | frontend/ | Incident investigation dashboard: list/filter, evidence, root cause, AI investigation | http://127.0.0.1:5173 |
| Python AI service | ai-service/ | GET /health, POST /api/ml/root-cause/predict, POST /api/investigations | http://127.0.0.1:8000/health |
| Simulated services | simulated-services/ | Four HTTP services, order workflow and fault simulation | Ports 8082-8085 |
| Event Observer | simulated-services/event-observer/ | Kafka consumer and health | http://127.0.0.1:8086/actuator/health |
| Kafka | simulated-services/docker-compose.yml | Local event broker, KRaft | localhost:9092 |
| Prometheus | simulated-services/monitoring/ | Optional metrics scraping and queries | http://127.0.0.1:9090 |
| Design notes | docs/ | Architecture and event contract | — |

The foundation backend and AI-service health endpoints return HTTP 200 and JSON:
`{"status":"UP","service":"backend"}` or
`{"status":"UP","service":"ai-service"}`.
They confirm process liveness only. The dashboard polls backend, AI-service and Prometheus status; health does not
prove the entire incident pipeline is ready.


## Implemented architecture

```mermaid
flowchart TD
    Dashboard[React Dashboard] --> Backend[Spring Boot Backend]

    Backend --> Detection[Incident Detection]
    Backend --> IncidentAPI[Incident APIs]

    Detection --> Prometheus[Prometheus]
    Detection --> Kafka[Kafka]

    Prometheus --> User[User Service]
    Order[Order Service] --> Kafka
    Payment[Payment Service] --> Kafka
    Inventory[Inventory Service] --> Kafka

    Kafka --> Observer[Event Observer]

    Dashboard --> AI[Python AI Service]
    AI --> Backend
    AI --> Prometheus
    AI --> ML[ML Root Cause]
    AI --> Investigation[AI Investigation]
```

Kafka is an event stream alongside synchronous HTTP calls. Event Observer only
validates and logs events. The backend's incident detection engine consumes
the same topic and Prometheus instance to detect and publish incidents; see
[incident-detection.md](docs/incident-detection.md). The AI service's
`POST /api/ml/root-cause/predict`, `GET /api/ml/root-cause/for-incident/{id}`
and `POST /api/investigations` are independently callable HTTP capabilities -
none is wired into the backend automatically (see
[ml-root-cause.md](docs/ml-root-cause.md) and
[ai-investigation.md](docs/ai-investigation.md) for why). The React dashboard
(Step 8) is the first caller of all of them from a browser - the backend and
AI service each grant it a narrow, explicit CORS allowance (no wildcard; see
below) rather than opening up generally. The investigation agent reads
incidents from the backend and telemetry from Prometheus itself; it does not
require a paid LLM key to run (see the investigation guide's deterministic
fallback).

## Planned investigation architecture

Incident detection (Step 5), ML root-cause prediction (Step 6), the AI
investigation agent (Step 7), and the React dashboard (Step 8) are implemented.
The dashboard currently calls the Spring Boot incident APIs and the Python AI
service directly. The diagram below shows the planned backend-mediated
investigation flow; the Spring Boot Investigation API and its orchestration
of the Python service remain future work.

```mermaid
flowchart TD
    UI[React Dashboard] --> API[Spring Boot Backend]
    API --> INC[Incident Detection]
    API --> INV[Future Investigation API]
    INC --> PROM[Prometheus]
    INC --> KAFKA[Kafka]
    INV --> AI[Python FastAPI AI Service]
    AI --> Backend
    AI --> Prometheus
    AI --> ML[ML Root Cause]
    AI --> LLM[AI Investigation Agent]
    API --> DB[Future PostgreSQL]
```

Order, Payment and Inventory publish events to Kafka; User Service provides
HTTP APIs and metrics but does not publish events. Event Observer and the
backend's incident detector consume those events. PostgreSQL persistence for
incidents, evidence, and reports remains planned, as shown above.
See [architecture decisions](docs/architecture.md).

## Technology stack

**Now:** Java 21, Spring Boot 3.5.x, Maven, React 19, TypeScript, Vite,
Vitest + React Testing Library, Python 3.12+, FastAPI, Uvicorn, Actuator,
Micrometer, Prometheus, JUnit tests, pytest, Spring Kafka, a Docker Compose
Kafka broker, scikit-learn (`RandomForestClassifier`) with pandas/joblib for
the Step 6 ML baseline, an OpenAI-compatible LLM call over `httpx` (no
vendor SDK) for the Step 7 investigation agent, Docker (multi-stage builds,
Compose profiles, healthchecks) and GitHub Actions for Step 9.

**Later:** cloud deployment and broader observability tooling
(centralized log aggregation, alerting) beyond what Steps 4/9 already cover.

## Ten-step development roadmap

Steps 1-9 are implemented. User-specified steps take precedence over the original
draft. Day 1 persistence and Day 2 reliability extend this original roadmap.

| Step | Scope | Status |
| --- | --- | --- |
| 1 | Monorepo, architecture, runnable applications, health endpoints | Implemented |
| 2 | Simulated microservices, HTTP order workflow, controlled failures, logs and tests | Implemented |
| 3 | Kafka event infrastructure, domain publishers, Event Observer and verification | Implemented |
| 4 | Monitoring and data collection: metrics, structured logs, optional Prometheus | Implemented |
| 5 | Deterministic incident detection engine, in-memory incident store and API | Implemented |
| 6 | Live-captured labeled dataset, scikit-learn root-cause classifier and prediction API | Implemented |
| 7 | LLM investigation agent grounded in evidence, with a deterministic fallback | Implemented |
| 8 | React incident investigation dashboard, calling the real backend/AI service APIs | Implemented |
| 9 | Docker containerization, Docker Compose, CI/CD, automated testing and observability | Implemented |
| 10 | Fault simulation, final verification, documentation and project completion | Implemented and verified |

Meaningful automated tests accompany behavior as it is added; Step 9
consolidates containerized testing and CI checks, while Step 10 focuses on
final fault simulation, documentation and project completion. Step 1 uses manual startup/HTTP/build smoke checks.

## Final verification and limitations

The [Step 10 report](docs/step-10-verification.md) records exact local test counts,
real fault-scenario results, failures and release gates. Earlier step results
below are historical and do not imply the final regression is green.
[CV/interview notes](docs/cv-project-description.md) explain the design and its limits.

The system has no authentication, cloud deployment or automatic remediation.
PostgreSQL mode provides durable application storage, an event inbox and a
transactional lifecycle outbox with at-least-once publication. Simulator
publication and default memory mode remain best effort. The small ML dataset
uses a row-level split with correlated-snapshot leakage risk; its recorded 1.00
accuracy is not production performance. The fake provider is a test double,
not evidence of a successful real LLM run. GitHub CI runner execution and browser
pixel verification must be reported separately from local API checks.

## Development prerequisites

- JDK 21 with JAVA_HOME configured and java on PATH.
- Maven 3.9+ on PATH. A Maven wrapper is not included.
- Node.js 22.12+ (Node 24 LTS recommended) and npm.
- Python 3.12+ with pip and venv.
- Git and a web browser.
- Internet access for dependency and Docker image downloads.
- For Kafka, Step 4 monitoring, and Step 9's containerized full-stack profile:
  Docker Desktop in Linux-container mode (WSL 2 backend on Windows), or
  Docker Engine with the Compose plugin on Linux. Kafka and Prometheus in Docker are
  required for the full host-process incident workflow (JDK/Node/Python above
  still needed for that); the full-stack Docker profile needs nothing
  beyond Docker itself, since Maven/Node/Python all run *inside* the build
  stages - see [docs/docker-ci-cd.md](docs/docker-ci-cd.md).

No PostgreSQL, Kafka, Docker, LLM key, or cloud account is needed for Steps 1-2.
Runtime compatibility references:
[Spring Boot 3.5](https://docs.spring.io/spring-boot/3.5/system-requirements.html),
[Vite](https://vite.dev/guide/), and
[FastAPI](https://fastapi.tiangolo.com/tutorial/first-steps/).

## Run locally

Open three terminals at the repository root. These commands target PowerShell.

**Backend:**

```powershell
cd backend
$env:SERVER_PORT = "8081"
mvn.cmd spring-boot:run
```

**Frontend (first run installs dependencies):**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

**AI service:**

```powershell
cd ai-service
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:BACKEND_BASE_URL = "http://127.0.0.1:8081"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On macOS/Linux, use `mvn`, `npm`, and `python3`; replace
`.\.venv\Scripts\python.exe` with `.venv/bin/python`.
For the backend on macOS/Linux, use `SERVER_PORT=8081 mvn spring-boot:run`
from `backend/` instead of the PowerShell environment assignment. For the AI
service, set `BACKEND_BASE_URL=http://127.0.0.1:8081` before starting Uvicorn.
Virtual-environment activation is optional when using its interpreter directly.
Stop each server with Ctrl+C.

## Verify Step 1

With all three servers running:

```powershell
Invoke-RestMethod http://127.0.0.1:8081/api/health
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expect status UP and the appropriate service name. Open
http://127.0.0.1:5173 in a browser and check that it shows
**AI Incident Investigator** with a System Status row; with only the backend
and AI service running (no Kafka/Prometheus/simulators yet), the incident
list correctly shows "Unable to reach incident backend" until those are also
started - see [Step 8 verification](#step-8-verification) below for running
the full stack and seeing real incidents. FastAPI also provides generated
API docs at http://127.0.0.1:8000/docs.

Build independently:

```powershell
cd backend
mvn.cmd package
cd ../frontend
npm.cmd run build
npm.cmd run test
cd ../ai-service
.\.venv\Scripts\python.exe -m pip check
```

The backend's incident detection engine has its own JUnit test suite
(`backend/src/test/java/.../incidents/`); the four simulators have their own
test suites too. The frontend build checks TypeScript and bundles the application.

## Configuration and repository hygiene

The project uses backend port 8081 at 127.0.0.1. Set `SERVER_PORT=8081`
when running locally, as shown above, to match the frontend and Compose setup.
Spring reads `SERVER_PORT` and `SERVER_ADDRESS`; the address defaults to
127.0.0.1. The unchanged backend configuration falls back to port 8080 only
if `SERVER_PORT` is unset. Change Vite's port with `npm.cmd run dev -- --port 5174`,
or Uvicorn's with `--port 8001`. Vite fails on occupied ports instead of silently
switching. No component needs secrets or environment files in Step 1.

Local .env files, virtual environments, dependencies, logs, and build output are
ignored by Git. Java and Python require exported environment variables;
Vite loads frontend `.env.local` automatically and Compose reads its own `.env`.
Commit package-lock.json and requirements.txt; do not commit generated output.
See each component README for its responsibility and commands.

## Verification on this workspace

Step 1 checks passed on 2026-09-23 with Java 21.0.10, Maven 3.9.12,
Node 24.13.1, npm 11.8.0, and Python 3.12.10:

- Maven package completed successfully.
- Frontend TypeScript check and Vite production build passed.
- Python pip check reported no broken requirements.
- Spring Boot started and GET /api/health returned HTTP 200 with the expected JSON.
- FastAPI started and GET /health returned HTTP 200 with the expected JSON.
- Vite returned HTTP 200; headless Chrome executed React and rendered the project
  heading and "Frontend is running" status.
- Temporary verification servers were stopped after the checks.

The backend runtime check used port 8081, which is also the current project
port. Run the backend with this explicit setting:

```powershell
cd backend
$env:SERVER_PORT = "8081"
mvn.cmd spring-boot:run
```

Then use http://127.0.0.1:8081/api/health. This environment setting applies to the
current terminal. The React dashboard and Python AI service use the backend
for incident data.

## Step 4 verification

See [monitoring setup](docs/monitoring.md) and [recorded results](docs/step-4-verification.md).
All four simulators expose /actuator/health and /actuator/prometheus.

## Step 5 verification

See [incident detection guide](docs/incident-detection.md) for the rules,
configuration and manual commands. `mvn -f backend/pom.xml test` runs 23 unit
and Spring context tests covering every detection rule, deduplication,
resolution, configuration binding and the incident API. Live verification
(`python simulated-services/scripts/verify_step5.py`, run against real Kafka
and Prometheus containers on 2026-09-23) passed all 43 checks: no false
incidents under normal traffic, correct detection of `PAYMENT_FAILURE`,
`INVENTORY_FAILURE`, `ORDER_FAILURE`, `SERVICE_UNAVAILABLE`, `HIGH_LATENCY`,
`HIGH_ERROR_RATE` and `DOWNSTREAM_FAILURE`, deduplication across repeated
evaluation cycles, resolution on recovery, and delivery of
`IncidentDetected`/`IncidentResolved` to the real Event Observer. The same run
also re-verified Steps 2-4 (125 further checks, all passing).

## Step 6 verification

See [ML root-cause guide](docs/ml-root-cause.md) for the feature schema,
dataset generation, training pipeline, API and full results. Summary of the
actual run on 2026-09-23: a 96-row dataset was captured live from real
Prometheus/Kafka telemetry across six controlled scenarios
(`ai-service/scripts/generate_dataset.py`); training
(`ai-service/scripts/train_model.py`) reached 1.00 held-out accuracy / 1.00
macro F1 on a stratified 72/24 train/test split (see the guide for why a
small, cleanly-separated dataset makes this an easy baseline, not a
production claim); `pytest` in `ai-service/` passed all 27 unit/integration
tests; live verification (`python simulated-services/scripts/verify_step6.py`)
passed all 38 checks, correctly ranking the true injected root cause #1 in
5/5 live scenarios - including two deliberately indirect cases where the
symptom was investigated as `ORDER_FAILURE` but the true cause was
payment-service or inventory-service. The same run then re-verified Step 5
(43 checks) and Steps 2-4 (125 further checks), all passing.

## Step 7 verification

See [AI investigation guide](docs/ai-investigation.md) for the full agent
architecture, prompt design, prompt-injection defense and results. Summary
of the actual run on 2026-09-24: `pytest` in `ai-service/` passed all 88
tests (27 from Step 6, 61 new for Step 7, including every `OpenAIProvider`
failure mapping against a mocked HTTP layer and a dedicated
prompt-injection-defense test). Live verification
(`python simulated-services/scripts/verify_step7.py`, against the real
running architecture - all four simulators, Event Observer, the Java
backend and `ai-service`) passed all 20 checks: a real forced payment
failure was detected by Step 5, independently confirmed by Step 6
(`payment-service`, confidence 0.535), then investigated by Step 7 with no
`LLM_API_KEY` configured - the deterministic fallback correctly identified
`payment-service` as the leading hypothesis (confidence 0.635), clearly
labeled itself as non-LLM-generated, and separated observed facts from the
ML prediction and from missing-evidence notes. Restarting with
`LLM_PROVIDER=fake` confirmed the LLM response-handling code path
separately. The same run then re-verified Step 6 (38 checks, 5/5 live
scenarios), Step 5 (43 checks) and Steps 2-4 (125 further checks) - 234
`PASS` lines in total, all passing.

## Step 8 verification

See the [dashboard's README](frontend/README.md) for the frontend
architecture and [architecture decisions](docs/architecture.md#step-8-react-incident-dashboard)
for the CORS changes and the new AI-service endpoint it uses. Summary of the
actual run on 2026-09-24: `tsc --noEmit` reports no TypeScript errors,
`npm run build` succeeds, and `npm run test` (Vitest + React Testing
Library) passed all 20 tests - rendering the real incident/root-cause/
investigation JSON shapes through the actual components, covering loading,
error and empty states, and asserting a fallback investigation is visibly
labeled "Evidence-based fallback" while an LLM one is labeled
"LLM-generated investigation" with its provider/model shown. `pytest` in
`ai-service/` passed all 92 tests (61 from Step 7, plus new tests for the
Step 8 `GET /api/ml/root-cause/for-incident/{id}` endpoint's 200/404/502/503
paths). `mvn test` in `backend/` still passes all 23 tests after adding
`WebConfig`.

Live verification (`python simulated-services/scripts/verify_step8.py`,
against the real running architecture including the Vite dev server) passed
all 16 checks: a real forced payment failure was detected by Step 5; the
backend granted CORS to the Vite dev origin on `GET /api/incidents` and
returned real recorded evidence; a disallowed origin was rejected outright
(HTTP 403, not just a missing header); the AI service's
`for-incident` endpoint returned a real, telemetry-backed prediction with
CORS granted to the same origin; `POST /api/investigations` returned a real
structured investigation with CORS granted; the incident's `RESOLVED` status
was confirmed reachable after recovery; and stopping the backend was
confirmed to actually make it unreachable (exercising, not just assuming,
the dashboard's error-state path). The same run then chained and re-passed
Step 7 (20 checks), Step 6 (38 checks), Step 5 (43 checks) and Steps 2-4
(125 further checks) - 252 `PASS` lines across the whole chain - and the
Compose stack was brought down cleanly at the end.

A separate live session (full stack running, a real `PAYMENT_FAILURE`
incident present) confirmed the exact JSON payloads the running dashboard's
API layer receives match the fixtures the Vitest suite renders - e.g. the
live `for-incident` response was
`{"prediction":{"root_cause":"payment-service","confidence":0.635},...}`
with `Access-Control-Allow-Origin: http://127.0.0.1:5173` present, and a
live investigation returned `generated_by:"fallback"` with
`likely_root_cause.service:"payment-service"`. A pixel-level browser
screenshot of the running dashboard was attempted (via a one-off Playwright
install, not a project dependency) but could not be completed in this
environment: the ~137 MB Chromium binary download timed out repeatedly
against two different CDN mirrors. This is disclosed as a real gap, not
papered over - the API-level and component-rendering evidence above stands
in its place, but no one has visually confirmed pixels on screen for this
change.
