# AI Incident Investigator

An internship portfolio project for Software Engineering and AI/ML: build a
platform that gathers evidence from simulated microservices, detects incidents,
predicts probable causes with ML, and uses an LLM to write evidence-based reports.

**Current state: Step 3 of 10 - Kafka event infrastructure.** The existing
HTTP microservices now publish domain events to a local Kafka broker, and an
Event Observer consumes and logs them. The Step 1 foundations and Step 2 APIs,
failure simulation, compensation and correlation behavior remain in place.

See the [simulator guide](simulated-services/README.md) for startup commands and
[event contract](docs/events.md) for the Kafka schema and delivery limitations.
PostgreSQL, incident detection, ML, LLMs, dashboard functionality, centralized
monitoring, broader container deployment and CI/CD remain future work.

## Goals

- Practice understandable service boundaries, HTTP APIs, and event-driven systems.
- Build reproducible simulated incidents and an evidence trail.
- Evaluate ML predictions rather than inventing confidence scores.
- Ground future LLM reports in collected evidence and state uncertainty.
- Add automated tests, observability, and delivery tooling as the system grows.

## Current components

| Component | Location | Implemented behavior | Default URL |
| --- | --- | --- | --- |
| Java backend | backend/ | GET /api/health | http://127.0.0.1:8080/api/health |
| React frontend | frontend/ | Static foundation page rendered by React | http://127.0.0.1:5173 |
| Python AI service | ai-service/ | GET /health | http://127.0.0.1:8000/health |
| Simulated services | simulated-services/ | Four HTTP services, order workflow and fault simulation | Ports 8082-8085 |
| Event Observer | simulated-services/event-observer/ | Kafka consumer and health | http://127.0.0.1:8086/actuator/health |
| Kafka | simulated-services/docker-compose.yml | Local event broker, KRaft | localhost:9092 |
| Design notes | docs/ | Architecture and event contract | — |

The foundation backend and AI-service health endpoints return HTTP 200 and JSON:
`{"status":"UP","service":"backend"}` or
`{"status":"UP","service":"ai-service"}`.
They confirm process liveness only. The frontend does not check other services.


## Implemented Step 3 architecture

```mermaid
flowchart TD
    Client --> Order["Order :8083"]
    Client --> User["User :8082"]
    Order -->|HTTP reserve / release| Inventory["Inventory :8085"]
    Order -->|HTTP payment| Payment["Payment :8084"]
    Order -->|JSON events| Kafka["Kafka :9092 / incident-events"]
    Inventory -->|JSON events| Kafka
    Payment -->|JSON events| Kafka
    Kafka --> Observer["Event Observer :8086"]
```

Kafka is an event stream alongside synchronous HTTP calls. Event Observer only
validates and logs events; it is not the future incident detector.

## Planned investigation architecture

The simulator-to-Kafka link below is implemented; the other links are planned.
The incident and investigation modules will belong to one Spring Boot application.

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
    AI --> ML["ML anomaly / root-cause prediction"]
    AI --> LLM["LLM evidence-based investigation"]
    Sim["Order / Payment / Inventory"] -->|Events| Kafka["Apache Kafka"]
    Kafka --> Events
    Obs["Observability (planned)"] -.-> Backend
    Obs -.-> Sim
    Obs -.-> AI
```

The browser will call Java; Java will orchestrate investigations and call Python.
Three simulators already publish events to Kafka. The investigation backend will
consume the stream in a later step; currently only Event Observer consumes it.
PostgreSQL will hold incidents, evidence, and reports owned by the backend.
Contracts and failure handling will be designed in the relevant development step.
See [architecture decisions](docs/architecture.md).

## Technology stack

**Now:** Java 21, Spring Boot 3.5.x, Maven, React, TypeScript, Vite,
Python 3.12+, FastAPI, Uvicorn, simulator Actuator health endpoints, JUnit tests,
Spring Kafka and a Docker Compose Kafka broker.

**Later:** PostgreSQL, ML tooling, an LLM integration, broader Docker deployment,
GitHub Actions, centralized observability tooling, and system-level test suites.
Specific ML models, LLM providers, and monitoring tools are intentionally undecided.

## Ten-step development roadmap

Steps 1-3 are implemented. The requested sequence places simulators in Step 2
and Kafka in Step 3; persistence and the remaining roadmap are provisional.

| Step | Scope | Status |
| --- | --- | --- |
| 1 | Monorepo, architecture, runnable applications, health endpoints | Implemented |
| 2 | Simulated microservices, HTTP order workflow, controlled failures, logs and tests | Implemented |
| 3 | Kafka event infrastructure, domain publishers, Event Observer and verification | Implemented |
| 4 | Incident/evidence domain, PostgreSQL persistence, initial APIs and tests | Planned |
| 5 | Rule-based incident detection, evidence correlation, investigation lifecycle | Planned |
| 6 | Dataset preparation, ML training/evaluation and prediction API | Planned |
| 7 | LLM investigation grounded in evidence, report validation | Planned |
| 8 | React incident dashboard and investigation/report workflows | Planned |
| 9 | Docker development environment, monitoring and observability | Planned |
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
- For Step 3: Docker Desktop in Linux-container mode (WSL 2 backend on Windows),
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
**AI Incident Investigator** and **Frontend is running**.
FastAPI also provides generated API docs at http://127.0.0.1:8000/docs.

Build independently:

```powershell
cd backend
mvn.cmd package
cd ../frontend
npm.cmd run build
cd ../ai-service
.\.venv\Scripts\python.exe -m pip check
```

The foundation backend currently has no automated Java tests; the four simulators
have their own test suites. The frontend build checks TypeScript and bundles the application.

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
