# Docker, Compose and CI/CD - Step 9

Steps 1-8 already ran as host processes (`java -jar`, `uvicorn`, `npm run dev`)
with only Kafka and Prometheus containerized (`simulated-services/docker-compose.yml`,
the "monitoring" profile). Step 9 containerizes the remaining eight
applications and adds a GitHub Actions pipeline, without changing anything
about how those applications behave - the same jars, the same FastAPI app,
the same React build, just packaged and networked differently.

```text
Steps 1-8  ->  host processes + containerized Kafka/Prometheus (unchanged, still works)
Step 9     ->  the same eight applications, also runnable as containers,
               orchestrated together, with a CI pipeline that checks all of it
```

## Why local development is unaffected

`simulated-services/docker-compose.yml` gained a **new Compose profile**,
`full-stack`, containing the eight application services. It does not touch
the existing `kafka` service (no profile - always available) or replace the
existing `monitoring` profile's `prometheus` service (unchanged; `prometheus`
now *also* belongs to `full-stack`, so it starts either way). Concretely:

| Command | What starts | Used by |
| --- | --- | --- |
| `docker compose up -d` | Kafka only | unchanged |
| `docker compose --profile monitoring up -d` | Kafka + Prometheus | unchanged - every `verify_step2..8.py` |
| `docker compose --profile full-stack up -d --build` | Kafka + Prometheus + all 8 app containers | **new** - Step 9 |

Because these are separate, mutually exclusive workflows (the containerized
apps bind the same host ports 8081-8086/8000/5173 the host processes use),
you run one or the other, not both at once - see
[step-9-verification.md](step-9-verification.md) for exactly how the two are
sequenced during verification.

## Optional local PostgreSQL (Day 1)

The `persistence` profile adds a PostgreSQL 17 service for local development.
The backend uses its in-memory store by default. To persist incidents, set
`BACKEND_SPRING_PROFILES_ACTIVE=postgres` in `simulated-services/.env` and
start both the `full-stack` and `persistence` profiles. Flyway migrates the
schema during backend startup; the backend waits for PostgreSQL's health check.
The AI service keeps investigations in memory by default. To persist them,
also set `INVESTIGATION_STORE=postgres`; its table is created by the backend's
Flyway migration before the AI service starts.

From `simulated-services/`, copy `.env.example` to `.env` and replace
`POSTGRES_PASSWORD` with a local password. Compose reads `.env` from this
directory; Git ignores it. The database listens on `127.0.0.1:5432` by default,
or the loopback port set by `POSTGRES_PORT`. Other containers on the same Compose
network reach it as `postgres:5432`.

```powershell
Copy-Item .env.example .env
# Edit .env and replace the POSTGRES_PASSWORD placeholder before starting.
docker compose --profile persistence up -d postgres
docker compose --profile persistence ps postgres
docker compose --profile persistence exec -T postgres psql -U ai_investigator -d ai_incident_investigator -Atc 'SELECT 1'
docker compose --profile persistence stop postgres
```

For the persistent full stack, set `BACKEND_SPRING_PROFILES_ACTIVE=postgres`
and `INVESTIGATION_STORE=postgres` in `.env`, then run from `simulated-services/`:

```powershell
docker compose --profile full-stack --profile persistence up -d --build
docker compose --profile full-stack --profile persistence ps
```

Leave `BACKEND_SPRING_PROFILES_ACTIVE` empty to run the existing in-memory
backend with `--profile full-stack` alone. The `POSTGRES_JDBC_URL` passed to
the backend uses the Compose service name `postgres`; changing the host's
`POSTGRES_PORT` does not change the container-to-container port 5432.

The `postgres-data` named volume retains database files when the container is
stopped or recreated. `docker compose down` also retains named volumes; using
`down --volumes` removes them and therefore deletes local database data. The
health check uses `pg_isready` to confirm server readiness, while the `psql`
command above checks a real SQL connection using the example user and database.
If you override those names, use your configured names in the command.
The image reads `POSTGRES_USER`, `POSTGRES_DB`, and `POSTGRES_PASSWORD` when it
initializes a new data directory. Changing those variables later does not
update existing roles or databases. Do not use this local Compose configuration
as a production credential or network policy.

## Docker architecture

```mermaid
flowchart TD
    subgraph Docker network
        Kafka["kafka :19092 (internal)"]
        Prom["prometheus :9090"]
        User["user-service :8082"]
        Order["order-service :8083"]
        Payment["payment-service :8084"]
        Inventory["inventory-service :8085"]
        Observer["event-observer :8086"]
        Backend["backend :8081"]
        AI["ai-service :8000"]
        Frontend["frontend (nginx) :80"]
    end
    Browser["Your browser"] -->|http://127.0.0.1:5173| Frontend
    Browser -->|http://127.0.0.1:8081, :8000| Backend
    Browser -->|http://127.0.0.1:8000| AI
    Order -->|http://inventory-service:8085| Inventory
    Order -->|http://payment-service:8084| Payment
    Order & Payment & Inventory -->|kafka:19092| Kafka
    Kafka --> Observer
    Kafka --> Backend
    Backend -->|http://prometheus:9090| Prom
    AI -->|http://backend:8081| Backend
    AI -->|http://prometheus:9090| Prom
    Prom -->|user-service:8082 etc.| User & Order & Payment & Inventory
```

**The one rule that matters**: container-to-container calls use the Compose
service name (`kafka`, `backend`, `prometheus`, `inventory-service`, ...),
never `localhost` or `host.docker.internal`. The single exception is the
browser itself (`VITE_BACKEND_URL`/`VITE_AI_SERVICE_URL`), which runs outside
the Docker network entirely and must use the host-published address - see
"Frontend build args" below.

## Dockerfiles

| Service | Base images | Notes |
| --- | --- | --- |
| backend, user/order/payment/inventory-service, event-observer | `maven:3.9-eclipse-temurin-21` (build) -> `eclipse-temurin:21-jre-alpine` (runtime) | Multi-stage: Maven and the JDK never reach the final image, only the built jar. Non-root `app` user. |
| ai-service | `python:3.12-slim` (single stage) | No build/runtime split - pip installs published wheels (numpy/pandas/scikit-learn/fastapi/etc. all ship manylinux wheels), so a separate build stage saves nothing here. Ships the *committed* `data/` and `models/` (the Step 6 dataset and trained artifact - `git ls-files ai-service/models` confirms they're tracked), so the container has a working ML prediction endpoint immediately. Non-root `appuser`. |
| frontend | `node:22-alpine` (build) -> `nginx:1.27-alpine` (runtime) | Multi-stage: Node/npm/`node_modules` never reach the final image, only `dist/`. nginx's own default config already drops request-handling worker processes to its unprivileged `nginx` user - see the Dockerfile comment for why the master process still needs root (binding port 80). |

Each Dockerfile has a `HEALTHCHECK` (see Health/readiness below), an
`EXPOSE` for its one port, and a `.dockerignore` next to it (excludes
`target/`, `node_modules/`, `.venv/`, `dist/`, and `.env*` except
`.env.example`, keeping build context small and secrets out of the image).

No Dockerfile contains a secret or an API key. `ai-service`'s `LLM_API_KEY`
is read from an environment variable at container start, exactly like the
existing host-process setup - see Security below.

### Frontend build args

Vite bakes `import.meta.env.VITE_*` values into the JavaScript bundle at
**build time** - they cannot be changed by a runtime environment variable
the way a normal server reads `os.getenv(...)`. The frontend's own code
(running in the browser, not in Docker) cannot resolve a Compose service
name like `backend`, so `VITE_BACKEND_URL`/`VITE_AI_SERVICE_URL` must be
whatever address the *browser* can reach - the host-published ports, same
as every other step's default (`http://127.0.0.1:8081`,
`http://127.0.0.1:8000`). These are passed as Docker build args in
`docker-compose.yml`'s `frontend.build.args`, not as a Compose
`environment:` block (which would have no effect on an already-built static
bundle).

## Docker Compose services (full-stack profile)

All environment variables below use Docker service names for
container-to-container calls - see the table in
[architecture.md](architecture.md#step-9-docker--cicd) for the full list if
duplicated there. Highlights:

- `payment-service` additionally passes through `SIMULATED_FORCE_FAILURE`,
  `SIMULATED_FAILURE_RATE` and `SIMULATED_LATENCY_MS` from the *host's*
  shell environment (default off), the same controlled-failure knobs Steps
  2/5-8 already use against host processes - this lets
  `verify_step9.py`'s end-to-end scenario (and anyone else) trigger a real
  payment failure inside the container by recreating just that one service
  with an overridden environment: `docker compose up -d --no-deps
  payment-service` with `SIMULATED_FORCE_FAILURE=true` set in the calling
  shell.
- `ai-service` reads `LLM_API_KEY`/`LLM_PROVIDER` from the host shell (via
  `${LLM_API_KEY:-}`), defaulting to empty - the deterministic fallback
  investigation runs unless you actually export a real key first (see
  Security).
- `inventory-service` sets `INVENTORY_INITIAL_STOCK: 100` (a nicer
  out-of-the-box demo quantity than the default 10 - not an architecture
  change, just a friendlier default for manual exploration).

### Startup ordering and readiness

`depends_on: ... condition: service_healthy` is used throughout precisely
*because* plain `depends_on` only waits for a container to **start**, not for
its application to be ready to accept traffic - a JVM or Uvicorn process
that hasn't finished booting yet would otherwise receive traffic (or Kafka
connections) before it can handle them. Every service that other services
depend on has a real `HEALTHCHECK`:

| Service | Healthcheck |
| --- | --- |
| kafka | existing: `kafka-topics.sh --list` succeeds |
| prometheus | existing: `GET /-/ready` |
| user/order/payment/inventory-service, event-observer | `GET /actuator/health` (Spring Boot Actuator, already added in Step 4) |
| backend | `GET /api/health` (Step 1's own endpoint - backend has no Actuator dependency, and didn't need one for this) |
| ai-service | a Python one-liner hitting `GET /health` (no `curl`/`wget` in `python:3.12-slim`, so this avoids adding an extra OS package just for the healthcheck) |
| frontend | `GET /` against nginx |

`order-service` depends on `inventory-service` and `payment-service` being
*healthy* (not just started) before it starts, since a real order can fail
those downstream calls otherwise; `backend` depends on `kafka` and
`prometheus` healthy; `ai-service` and `frontend` depend on `backend`
healthy (and `frontend` also on `ai-service`).

## Observability improvements

Nothing from Step 4 was replaced. What changed:

- **A second Prometheus scrape job**, `simulated-services-docker`, added to
  `simulated-services/monitoring/prometheus.yml` alongside the existing
  `simulated-services` job. It targets the four simulators by Docker
  service name instead of `host.docker.internal`. Every existing PromQL
  query in this project (`PrometheusTelemetry.java`,
  `generate_dataset.py`, `telemetry.py`) explicitly filters
  `job="simulated-services"`, so this is additive - it changes nothing
  about how Steps 5-8 read metrics, and simply shows as "down" (harmlessly)
  whenever the full-stack containers aren't running.
- **Container health is now visible** via `docker compose ps` (the `Health`
  column) and each container's own `HEALTHCHECK`, not just an HTTP probe you
  have to run yourself.
- **Structured JSON logs, service names and correlation IDs are unchanged**
  - they still work exactly as Steps 2-4 built them; `docker compose logs
  <service>` now just shows those same lines. `verify_step9.py` reads
  `event-observer`'s container logs the same way earlier verify scripts read
  its local host-process log file, looking for the same
  `"operation":"EVENT_RECEIVED"` structured field.
- No Elasticsearch/Loki/Kibana/etc. was added - out of scope by design (see
  the Step 9 prompt's own boundaries).

## CI/CD (`.github/workflows/ci.yml`)

```text
push / pull request
        |
    checkout
        |
        +--> java-tests (matrix: backend + 5 simulators, mvn test)
        +--> python-tests (ai-service, pytest)
        +--> frontend (npm ci, tsc --noEmit + vite build, vitest)
        +--> docker-builds (matrix: all 8 Dockerfiles, build only, not pushed)
        +--> compose-config (docker compose --profile full-stack config --quiet)
        |
    ci-result (fails if any of the above failed)
```

No job requires a secret - `docker/build-push-action` runs with `push: false`,
so images are built (proving every Dockerfile actually works) and discarded,
never published anywhere. GitHub Actions' cache (`cache: maven` / `cache:
pip` / `cache: npm` for the test jobs, `type=gha` for the Docker layer cache)
speeds up repeat runs without needing any external service.

`fail-fast: false` on both matrices means one broken service's tests/build
don't hide the results of the other five - useful for actually diagnosing
which service regressed.

No automatic deployment step exists, on purpose - Step 9's brief explicitly
excludes cloud deployment.

## How to run it

All commands from the repository root (PowerShell); adjust for macOS/Linux
by dropping `.cmd`/using `python3` as elsewhere in this project.

```powershell
# Start the full containerized stack (builds all 8 images on first run)
docker compose -f simulated-services/docker-compose.yml --profile full-stack up --build -d

# Check container status/health
docker compose -f simulated-services/docker-compose.yml ps

# Tail one service's logs
docker compose -f simulated-services/docker-compose.yml logs -f backend

# Rebuild just one image after a code change
docker compose -f simulated-services/docker-compose.yml build backend
docker compose -f simulated-services/docker-compose.yml up -d --no-deps backend

# Trigger a controlled payment failure inside the running container
$env:SIMULATED_FORCE_FAILURE = "true"
docker compose -f simulated-services/docker-compose.yml up -d --no-deps payment-service
Remove-Item Env:\SIMULATED_FORCE_FAILURE   # or set back to "false" and re-apply

# Stop everything (containers removed, named volumes kept)
docker compose -f simulated-services/docker-compose.yml --profile full-stack down

# Validate the compose file without starting anything
docker compose -f simulated-services/docker-compose.yml --profile full-stack config --quiet
```

## Running CI checks locally

```powershell
cd backend; mvn -B test; cd ..
foreach ($svc in "user-service","order-service","payment-service","inventory-service","event-observer") {
  mvn -B -f "simulated-services/$svc/pom.xml" test
}
cd ai-service; .\.venv\Scripts\python.exe -m pytest tests -q; cd ..
cd frontend; npm ci; npm run build; npm run test; cd ..
docker compose -f simulated-services/docker-compose.yml --profile full-stack config --quiet
```

## Security

- `.gitignore` already excludes `.env`/`.env.*` (keeping `.env.example`) at
  the repository root, covering `ai-service/.env` and `frontend/.env.local`.
- No Dockerfile contains a secret, API key, password or token.
- `LLM_API_KEY` flows: host shell/`.env` -> `docker compose` variable
  substitution -> the `ai-service` container's environment at runtime. It
  is never written into an image layer, never logged (see
  `docs/ai-investigation.md`'s observability section), and defaults to
  empty (deterministic fallback investigations, no LLM call).
- CI needs zero secrets: no registry login, no API keys, nothing pushed.
- See [step-9-verification.md](step-9-verification.md) for the actual
  repository-wide secret scan performed for this step and its results.

## Known limitations

- Docker Desktop's network in this development environment intermittently
  fails DNS resolution against Docker Hub's CDN mid-pull (also observed
  independently downloading a Playwright browser binary in Step 8) - a
  build can need one retry. This is an environment characteristic, not a
  Dockerfile defect; `docs/step-9-verification.md` records exactly which
  builds needed a retry and why.
- No image is pushed to any registry (by design - out of scope for Step 9).
- No Kubernetes/Helm/Terraform - out of scope by design.
- No horizontal scaling, load balancing, or multi-node orchestration - this
  is a one-container-per-service local Compose stack, not a production
  deployment topology.
- `frontend`'s nginx master process still runs as root to bind port 80 and
  supervise workers (which do run unprivileged); a fully rootless nginx
  setup (binding >1024 and adjusting the pid path) was judged unnecessary
  complexity for this project's scope - documented, not hidden.
- Prometheus/Grafana-style long-term dashboards, alerting rules, and
  centralized log aggregation remain out of scope, consistent with "clean
  internship-level observability, not an enormous production platform."

## Final fault suite

Run `python simulated-services/scripts/verify_step10.py --build` from the root
with the stack stopped. `--frontend-port 5174` temporarily avoids an occupied
5173 and adds the corresponding backend/AI CORS origin; normal configuration
is unchanged. The script explicitly disables paid LLM calls, tests fallback,
then exercises the fake provider separately. See [results](step-10-verification.md).

The backend and AI service still query the host-gateway `simulated-services`
scrape job. The Docker-name job alone does not prove that their telemetry path
works; Step 10 requires all four targets UP in both jobs. Java and Python calls
to Prometheus itself use its Docker name, but the selected scrape targets remain
host-gateway addresses. Frontend nginx retains a root master process.

The CI result job rejects failed, cancelled or skipped dependencies. CI also
runs the fault verifier's unit tests; it does not automatically run the full
live fault suite or deploy/publish images. GitHub runner execution remains
separate from local verification.
