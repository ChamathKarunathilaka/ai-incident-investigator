# AI Incident Investigator

An internship portfolio project for Software Engineering and AI/ML: build a
platform that gathers evidence from simulated microservices, detects incidents,
predicts probable causes with ML, and uses an LLM to write evidence-based reports.

**Current state: Step 8 of 10 - React incident investigation dashboard.**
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
configured or the call/response fails. The React frontend (Step 8) is now a
real incident investigation dashboard - list/filter/select incidents, see
their Step 5 evidence, Step 6 root-cause probabilities and a Step 7
investigation on demand - calling the real backend and AI service APIs, not
mock data. The four simulators still expose HTTP/JVM and business metrics
through Actuator, and the existing HTTP workflow, Kafka events, Event
Observer and correlation IDs remain intact.

See the [dashboard guide](docs/architecture.md#step-8-react-incident-dashboard)
for the frontend architecture and how to run it, the [AI investigation
guide](docs/ai-investigation.md) for the agent architecture, evidence/tool
layer, prompt design, prompt-injection defense and API, the [ML root-cause
guide](docs/ml-root-cause.md) for the feature schema, training pipeline, API
and results, the [incident detection guide](docs/incident-detection.md) for
rules, thresholds, deduplication and the API, the [monitoring
guide](docs/monitoring.md) for commands, metrics and limits, [simulator
guide](simulated-services/README.md) for APIs, and [event
contract](docs/events.md) for delivery semantics. PostgreSQL, broader
deployment and CI/CD remain future work.

## Goals

- Practice understandable service boundaries, HTTP APIs, and event-driven systems.
- Build reproducible simulated incidents and an evidence trail.
- Evaluate ML predictions rather than inventing confidence scores.
- Ground future LLM reports in collected evidence and state uncertainty.
- Add automated tests, observability, and delivery tooling as the system grows.

## Current components

| Component | Location | Implemented behavior | Default URL |
| --- | --- | --- | --- |
| Java backend | backend/ | GET /api/health, incident detection engine, GET /api/incidents | http://127.0.0.1:8080/api/health |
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
They confirm process liveness only. The frontend does not check other services.


## Implemented Step 8 architecture

```mermaid
flowchart TD
    Traffic --> Order["Order :8083"]
    Traffic --> User["User :8082"]
    Order -->|HTTP reserve / release| Inventory["Inventory :8085"]
    Order -->|HTTP payment| Payment["Payment :8084"]
    Order -->|JSON events| Kafka["Kafka :9092 / incident-events"]
    Inventory -->|JSON events| Kafka
    Payment -->|JSON events| Kafka
    Kafka --> Observer["Event Observer :8086"]
    Kafka --> Backend["Backend :8080 incident detection"]
    Prom["Prometheus :9090"] -->|scrape metrics| User
    Prom -->|scrape metrics| Order
    Prom -->|scrape metrics| Payment
    Prom -->|scrape metrics| Inventory
    Prom -->|PromQL| Backend
    Backend -->|IncidentDetected / IncidentResolved| Kafka
    Dashboard["React dashboard :5173"] -->|GET /api/incidents, /api/incidents/id, /evidence| Backend
    Dashboard -->|GET /api/ml/root-cause/for-incident/id| AI["AI service :8000"]
    Dashboard -->|POST /api/investigations| AI
    AI -->|get_incident / get_incident_evidence| Backend
    AI -->|get_service_metrics| Prom
    AI -.->|LLM call, if configured| LLMProvider["LLM provider (OpenAI-compatible)"]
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

The simulator-to-Kafka, incident-detection, ML root-cause prediction and AI
investigation links below are implemented; the remaining links (a persisted
investigation module inside the Java backend, PostgreSQL, and the dashboard)
are planned. ML root-cause prediction (Step 6) and the investigation agent
(Step 7) already exist in the Python service as independently callable
endpoints (see above), not yet called automatically by Java.

```mermaid
flowchart TD
    UI["React frontend"] -->|HTTP / JSON| API["Spring Boot API"]
    subgraph Backend["Spring Boot backend"]
        API --> Incident["Incident module"]
        API --> Investigation["Investigation module"]
        Events["Event processing and detection"] --> Incident
        Investigation --> Incident
    end
    Incident -->|Persist incidents and evidence| DB[("PostgreSQL")]
    Investigation -->|Persist reports| DB
    Investigation -->|HTTP / JSON| AI["Python FastAPI service"]
    AI --> ML["ML root-cause prediction"]
    AI --> LLM["LLM evidence-based investigation"]
    Sim["Order / Payment / Inventory"] -->|Events| Kafka["Apache Kafka"]
    Kafka --> Events
    Obs["Observability (planned)"] -.-> Backend
    Obs -.-> Sim
    Obs -.-> AI
```

The browser will call Java; Java will orchestrate investigations and call Python.
Three simulators already publish events to Kafka. The investigation backend will
consume the stream in a later step; currently only Event Observer and the
backend's incident detector consume it. PostgreSQL will hold incidents,
evidence, and reports owned by the backend. Contracts and failure handling
will be designed in the relevant development step.
See [architecture decisions](docs/architecture.md).

## Technology stack

**Now:** Java 21, Spring Boot 3.5.x, Maven, React 19, TypeScript, Vite,
Vitest + React Testing Library, Python 3.12+, FastAPI, Uvicorn, Actuator,
Micrometer, Prometheus, JUnit tests, pytest, Spring Kafka, a Docker Compose
Kafka broker, scikit-learn (`RandomForestClassifier`) with pandas/joblib for
the Step 6 ML baseline, and an OpenAI-compatible LLM call over `httpx` (no
vendor SDK) for the Step 7 investigation agent.

**Later:** PostgreSQL, broader Docker deployment, GitHub Actions, broader
observability tooling, and system-level test suites.

## Ten-step development roadmap

Steps 1-8 are implemented. User-specified steps take precedence over the original
draft; persistence and the remaining roadmap are provisional.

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
| 9 | Broader Docker deployment and observability | Planned |
| 10 | Integration/end-to-end tests, GitHub Actions CI/CD and final documentation | Planned |

Meaningful automated tests will accompany behavior as it is added; Step 10
consolidates system-level checks. Step 1 uses manual startup/HTTP/build smoke checks.

## Development prerequisites

- JDK 21 with JAVA_HOME configured and java on PATH.
- Maven 3.9+ on PATH. A Maven wrapper is not included.
- Node.js 22.12+ (Node 24 LTS recommended) and npm.
- Python 3.12+ with pip and venv.
- Git and a web browser.
- Internet access for dependency and Docker image downloads.
- For Kafka and Step 4 monitoring: Docker Desktop in Linux-container mode (WSL 2 backend on Windows),
  or Docker Engine with the Compose plugin on Linux.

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
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On macOS/Linux, use `mvn`, `npm`, and `python3`; replace
`.\.venv\Scripts\python.exe` with `.venv/bin/python`.
Virtual-environment activation is optional when using its interpreter directly.
Stop each server with Ctrl+C.

## Verify Step 1

With all three servers running:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/api/health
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

Spring reads SERVER_PORT and SERVER_ADDRESS from the environment; defaults are
8080 and 127.0.0.1. Change Vite's port with `npm.cmd run dev -- --port 5174`,
or Uvicorn's with `--port 8001`. Vite fails on occupied ports instead of silently
switching. No component needs secrets or environment files in Step 1.

Local .env files, virtual environments, dependencies, logs, and build output are
ignored by Git. These applications do not automatically load .env files.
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

Port 8080 was already occupied on this machine, so the backend runtime check used
8081. To run here without changing the default configuration:

```powershell
cd backend
$env:SERVER_PORT = "8081"
mvn.cmd spring-boot:run
```

Then use http://127.0.0.1:8081/api/health. This environment setting applies to the
current terminal. The other components do not call the backend yet.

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
