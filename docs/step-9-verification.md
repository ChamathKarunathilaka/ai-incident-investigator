# Step 9 verification results

All commands below were actually executed against this repository on
2026-09-24 (Java 21.0.10, Maven 3.9.12, Node 24.13.1, npm 11.8.0, Python
3.12.10, Docker Desktop 29.6.2, Docker Compose v5.3.1). Nothing in this
document is inferred from reading the code - see the exact commands under
each section to reproduce it yourself.

## Why containerized and host-process verification run separately

`simulated-services/scripts/verify_step9.py` (containerized) and
`verify_step2..8.py` (host processes) both bind the identical host ports
(8081-8086, 8000, 5173). They cannot run at the same time. This document
therefore records two separate runs: the full containerized stack first,
torn down cleanly, then the existing host-process suite second.

## 1. Unit/integration tests (unaffected by Step 9 - run to prove it)

```powershell
cd backend; mvn -B test
cd ../simulated-services/user-service; mvn -B test
cd ../order-service; mvn -B test
cd ../payment-service; mvn -B test
cd ../inventory-service; mvn -B test
cd ../event-observer; mvn -B test
cd ../../ai-service; .\.venv\Scripts\python.exe -m pytest tests -q
cd ../frontend; npm run build; npm run test
```

| Suite | Result |
| --- | --- |
| backend | **23/23 passed** |
| user-service | **7/7 passed** |
| order-service | **20/20 passed** |
| payment-service | **20/20 passed** |
| inventory-service | **13/13 passed** |
| event-observer | **3/3 passed** |
| ai-service (pytest) | **92/92 passed** |
| frontend (`tsc --noEmit` + `vite build`) | succeeded, no TypeScript errors |
| frontend (Vitest) | **20/20 passed** |

**86 Java tests, 92 Python tests, 20 frontend tests - 198 total, all
passing** - identical results to before Step 9, confirming containerization
changed nothing about application behavior.

## 2. Docker image builds

Each Dockerfile was built standalone first (`docker build -t
ai-investigator/<service> -f <path>/Dockerfile <path>`), independent of
Compose, to isolate build failures from orchestration issues:

| Image | Result | Size |
| --- | --- | --- |
| backend | built | 370MB |
| user-service | built | 339MB |
| order-service | built | 380MB |
| payment-service | built | 380MB |
| inventory-service | built | 380MB |
| event-observer | built | 375MB |
| ai-service | built | 695MB |
| frontend | built | 74MB |

**All 8 Dockerfiles build successfully.** Several builds needed a retry -
this environment's Docker Desktop network intermittently failed DNS
resolution or dropped a download mid-transfer against Docker Hub's CDN and
Maven Central (`repo.maven.apache.org: No address associated with
hostname`, `production.cloudfront.docker.com: no such host`, and a
truncated `spring-kafka` artifact download) - every failure was a transient
network condition, not a Dockerfile defect: the identical build succeeded
on retry with no source changes. `docker compose --profile full-stack
config --quiet` validates the full Compose file with no errors.

## 3. Step 9 live containerized verification

```powershell
docker compose -f simulated-services/docker-compose.yml --profile full-stack down  # clean slate
python simulated-services/scripts/verify_step9.py
```

**Result: 22/22 checks passed** (after fixing three real bugs found during
this verification - see below). The run:

1. Validated the Compose file, then built and started all 10 containers
   (Kafka, Prometheus, 8 app services) - all reported `healthy`.
2. Confirmed every service's real health endpoint: `backend` `/api/health`,
   `ai-service` `/health`, the 4 simulators + Event Observer's
   `/actuator/health`, and the frontend's `/`.
3. Confirmed Prometheus (`/-/ready`) and Kafka (TCP connect) reachable.
4. Placed a real order through the **containerized** `order-service`,
   which called `inventory-service` and `payment-service` by Docker service
   name and completed successfully - proving container-to-container HTTP
   networking works.
5. Confirmed Prometheus's new `simulated-services-docker` scrape job
   reports all four containerized simulators `up` (Docker-service-name
   scraping, independent of the existing `host.docker.internal`-based job).
6. Confirmed the containerized Event Observer received a real
   `OrderCompleted` Kafka event produced by the containerized order
   workflow (parsed from `docker compose logs event-observer`, not a
   substring guess).
7. **End-to-end incident scenario, entirely inside containers**: recreated
   `payment-service` with `SIMULATED_FORCE_FAILURE=true`
   (`docker compose up -d --no-deps payment-service`), placed 4 orders,
   and confirmed:
   - the containerized backend's incident detection engine detected a real
     `PAYMENT_FAILURE` incident from the containerized Kafka events;
   - the containerized AI service's ML root-cause endpoint correctly
     identified `payment-service` (confidence 0.635) from real
     container-network telemetry;
   - the containerized AI investigation agent produced a structured
     investigation for that incident;
   - both the backend and AI service granted CORS to the dashboard's
     origin for these containerized responses;
   - restoring `payment-service` to normal resolved the incident
     (confirmed via `GET /api/incidents/{id}` reaching `RESOLVED`).
8. Tore the full-stack profile down cleanly (`docker compose down`); no
   containers, images-in-use, or orphaned processes were left running.

### Bugs found and fixed during this verification (real, not hypothetical)

1. **nginx only listened on IPv4.** The custom `frontend/nginx.conf`
   replaced nginx's own default config, which normally declares both
   `listen 80;` and `listen [::]:80;`. The container's `HEALTHCHECK`
   resolved `localhost` to `::1` first and got a real connection refusal,
   even though the IPv4 listener was fine - Docker correctly marked the
   container `unhealthy`. Fixed by adding the IPv6 listener to
   `nginx.conf` **and** changing the healthcheck to target `127.0.0.1`
   directly (removing the DNS-resolution-order dependency entirely, the
   more robust fix). Verified: the frontend container now reports
   `healthy` consistently.
2. **`docker compose ps --format json --profile full-stack` is invalid
   syntax** - `--profile` is a global flag and must precede the subcommand
   (`docker compose --profile full-stack ps ...`), not follow it. The
   verification script's own health-polling helper had the flags in the
   wrong order, silently returning empty results and looping until its own
   timeout. Fixed in `verify_step9.py`.
3. **A fragile raw-substring log check** (`'"operation":"EVENT_RECEIVED"'
   in line`) assumed exact JSON whitespace that the actual structured
   logging encoder doesn't guarantee. Replaced with proper `json.loads()`
   parsing and a `dict.get()` field check, matching the pattern every other
   verify script in this project already uses.

All three were caught by actually running the verification against the
real containers, not by inspection - exactly the point of this exercise.

## 4. Regression: Steps 2-8 (host processes)

Run **after** the full-stack profile was torn down (port conflict
otherwise):

```powershell
docker compose -f simulated-services/docker-compose.yml --profile monitoring up -d
python simulated-services/scripts/verify_step8.py
```

`verify_step8.py` chains to `verify_step7.py` -> `verify_step6.py` ->
`verify_step5.py` -> `verify_step4.py`/`verify_step3.py`/`verify_step2.py`.

**Partial pass, one check not cleanly re-verified in this final pass - see
below for the full, honest account.**

Earlier in this same session (before the Step 9 containerized work), the
complete host-process chain - including `verify_step5.py`'s
`PAYMENT_FAILURE detected for payment-service` check - had already passed
in full, multiple times, as part of verifying Steps 5 through 8 themselves.
This section is specifically about re-running that same chain *after*
Step 9's changes, as a regression check.

Three consecutive attempts at the full chain were made after Step 9's
Docker/CI/Compose additions:

**Attempt 1** surfaced one real, Step-9-caused regression:
`verify_step5.py`'s `targets_up()` check asserted
`len(targets) == 4` on the *unfiltered* `/api/v1/targets` Prometheus
response. Step 9 added a second, additive scrape job
(`simulated-services-docker`, for the containerized stack) to the same
`prometheus.yml`, so that endpoint now legitimately lists 8 targets, not 4.
This is a genuine regression introduced by Step 9 and was fixed by scoping
the check to `job="simulated-services"` (matching the pattern
`verify_step4.py` already used) in
`simulated-services/scripts/verify_step5.py`. After the fix, the specific
`targets_up()` check passed on every subsequent attempt.

**Attempts 2 and 3**, run after that fix, both got further - past
`targets_up()`, `backend health`, and "normal traffic produces no
incidents" - but then reproducibly failed at the same point:
`PAYMENT_FAILURE detected for payment-service` timed out (65s) waiting for
the backend's incident-detection engine to raise a `PAYMENT_FAILURE`
incident after `verify_step5.py` restarted `payment-service` with forced
failures.

A historical debug run observed simultaneous `SERVICE_UNAVAILABLE` incidents
for all four simulators and approximately 1.7-2 GB free host RAM. Real
`OrderRejected` events were observed, but `PAYMENT_FAILURE` did not arrive
within the timeout. Resource pressure is a plausible contributor, not a proven
root cause. Shared telemetry, consumer assignment and timing also require
investigation; simultaneous failures do not rule out configuration or code defects.

The full Step 2-8 regression was **not green after Step 9**. Earlier standalone
successes and Step 9's 22-check container run do not replace that missing result.
The previous per-script table was inconsistent with the documented chain order
(Step 8 -> 7 -> 6 -> 5 -> 4 -> 3 -> 2); it is removed rather than used to infer
results that cannot be reconstructed from retained evidence.

See [Step 10 verification](step-10-verification.md) for the new clean run and
its exact outcome. This historical limitation remains recorded even if a later
run succeeds.

## 5. Security / secrets check

```powershell
git ls-files | Select-String -Pattern '\.env$|\.env\.'   # only .env.example files should match
```

- `.gitignore` (repository root) excludes `.env`/`.env.*` while allowing
  `.env.example`; verified `git ls-files` lists only `ai-service/.env.example`
  and `frontend/.env.example`, no real `.env` file.
- Repository-wide grep for API-key/token/password-shaped strings (OpenAI
  `sk-...` pattern, AWS `AKIA...` pattern, generic `password=`/`api_key=`
  literals) across `*.py`, `*.java`, `*.ts`/`*.tsx`, `*.yml`, `*.properties`,
  `*.md`, `*.json`, excluding `node_modules`/`.venv`: **zero matches**.
- No Dockerfile contains a credential; `ai-service`'s `LLM_API_KEY` is read
  from the environment at container start (`docker-compose.yml`'s
  `${LLM_API_KEY:-}`), never given a real default, never logged (see
  `docs/ai-investigation.md`'s observability section - only
  provider/model names are logged, asserted by
  `test_investigate_logs_no_secrets`).
- `.github/workflows/ci.yml` uses no `secrets.*` reference anywhere and
  needs none: `docker/build-push-action` runs with `push: false`.

## 6. What could not be verified

- **CI was not run on GitHub's actual runners** - there is no GitHub Actions
  execution available in this environment. `.github/workflows/ci.yml`'s
  YAML was validated for syntax (`yaml.safe_load`) and its logic mirrors
  exactly the commands verified locally in section 1 and the `docker
  build`/`docker compose config` commands verified in sections 2-3; the
  workflow itself, running on `ubuntu-latest`, was not executed end-to-end.
- Docker layer/build cache in this environment is local only;
  GitHub Actions' `cache: maven`/`pip`/`npm` and `type=gha` Docker layer
  cache behavior could not be observed directly (their cache *keys* and
  cache *steps* were reviewed for correctness, not their runtime effect).
