# Step 10: final fault verification

Verification date: 2026-09-24. Final live verification is in progress; do not
interpret the implemented suite as a passing release gate. This report will
record the completed runs, including failures and reruns.

## Implemented

`simulated-services/scripts/verify_step10.py` owns a previously stopped full-stack
Compose deployment. It uses actual HTTP services, Kafka consumer logs, Prometheus,
incident APIs, the committed ML artifact and investigation APIs. No generated
JSON is substituted for the live scenario. Seven verifier unit tests separately
check correlation matching, deduplication and bounded polling semantics.

The suite refuses occupied ports/running project containers; builds images with
`--build`; explicitly clears LLM credentials in its temporary Compose override;
uses bounded polling and unchanged detector defaults; and tears down its owned
containers in `finally`. Named volumes, trained model and dataset are retained.
Reports are written even on failure. A failed scenario remains failed when later
independent scenarios run; they resume only after a healthy baseline is restored.

## Reproduce

From the repository root, with Docker Desktop running and project services stopped:

```powershell
python simulated-services/scripts/verify_step10.py --build
```

Reports default to `.verification/step10.json` (ignored local output). To preserve
an earlier report, pass `--report .verification/another-run.json`. When another
application owns dashboard port 5173, use `--frontend-port 5174`. This temporary
override changes the dashboard binding and backend/AI CORS origins; the normal
project configuration remains 5173, backend 8081, AI 8000. Alternate-port mode
requires a Compose version supporting `!override` (available in the installed
Compose). Prometheus's browser CORS remains configured for normal port 5173;
the alternate-port run verifies dashboard incident/ML/investigation APIs, not
the browser System Status panel's Prometheus request.

```powershell
python -m unittest discover -s simulated-services/scripts -p test_verify_step10.py -v
mvn.cmd -f backend/pom.xml test
ai-service/.venv/Scripts/python.exe -m pytest ai-service/tests -q
cd frontend
npm.cmd run typecheck
npm.cmd run test
npm.cmd run build
```

The five simulator/observer Maven projects are also tested independently. After
Step 10 tears down containers, Step 9 and the host-process regression can run
sequentially, never alongside the full-stack deployment:

```powershell
python simulated-services/scripts/verify_step9.py --frontend-port 5174
docker compose -f simulated-services/docker-compose.yml --profile monitoring up -d
python simulated-services/scripts/verify_step8.py --frontend-port 5174
```

Step 8 chains to 7, 6, 5, 4, 3 and 2. If the chain fails, its remaining scripts
are not implicitly passing. Each script stops the processes it owns; check
Compose cleanup separately if the chain exits early.

## Scenario contracts

| Scenario | Real stimulus and required checks |
| --- | --- |
| A Normal | Health of eight applications, successful order, correlated OrderCompleted event, both scrape jobs UP, no incident for a full 65-second observation window. |
| B Payment end-to-end | Force payment failures, real 422 orders, correlated PaymentFailed/OrderRejected events, failed-payment counter, PAYMENT_FAILURE/ORDER_FAILURE, Kafka IDs in evidence, payment ranked first, dashboard API CORS, fallback report, successful recovery order and resolution. |
| C Inventory | Five excessive-quantity requests return 409; correlated InventoryReservationFailed, INVENTORY_FAILURE, a fresh scraped failure-counter increase, inventory ranked first, successful normal order and resolution. |
| D Latency | Existing 1200 ms payment delay; establish a scraped HTTP counter baseline, generate requests until HIGH_LATENCY, measured evidence above the unchanged 1000 ms threshold, remove delay and resolve. |
| E Unavailable | Stop User Service, observe failed scrape and SERVICE_UNAVAILABLE evidence for that service, start it again and resolve. Force-payment-failure alone does not make Actuator health DOWN. |
| F Error rate | Existing failure-rate setting 1 plus 2200 ms delay exceeds the order client's 1500 ms read timeout. Generate real 504 responses until HIGH_ERROR_RATE; verify evidence exceeds the unchanged 0.2 threshold, restore payment and resolve. 422 declines alone are not 5xx errors. |
| G Deduplication | Keep payment failures active through three additional observed updatedAt values. Every poll rejects duplicate active type/service/dependency keys and requires the original incident ID. |
| H Recurrence | Repeat payment failure after resolution; require a new ID and the previous record still RESOLVED, then recover again. |
| I AI fallback | Explicitly unset credentials; require generated_by=fallback, provider=none, payment hypothesis, distinct observed/ML evidence and missing-evidence fields. Fake provider is exercised separately and explicitly labeled fake. |

The root-cause hypothesis is structurally separate from observed facts; fallback
does not fabricate an `inference` evidence item merely to satisfy a check. Actual
JSON responses are retained in the local report. API verification does not drive
a browser or prove rendered pixels.

## Unit and integration results

| Suite | Result in this session |
| --- | --- |
| Backend | 23 passed |
| User Service | 7 passed |
| Order Service | 20 passed |
| Payment Service | 20 passed |
| Inventory Service | 13 passed |
| Event Observer | 3 passed |
| AI service | 104 passed (92 existing + 12 correlation-evidence regression cases) |
| Frontend | 20 passed after correcting an asynchronous test assertion |
| Step 10 verifier | 7 passed |
| Standalone TypeScript and production build | Passed |

Total: **210 application tests plus 7 verifier tests = 217 passing tests**.
The initial frontend run had 19 passing / 1 failing: the test waited for an
affected-service label already present before the ML response, then synchronously
asserted `68.5%`. It now awaits that same probability assertion; no assertion was
removed and application code is unchanged. The rerun passed all 20 tests.

The sandbox initially blocked Vite child-process creation and pytest temporary
directories. Authorized reruns outside that sandbox passed. Those permission
errors are not recorded as application successes. pytest emitted two dependency
deprecation warnings; Java emitted the existing Mockito dynamic-agent warning.

## Live run history

1. Initial preflight refused port 5173, occupied by a separate project. No
   unrelated process was stopped. Subsequent runs use temporary port 5174.
2. `.verification/step10-live.json`: all eight images built, Compose validated,
   all ten long-running containers healthy. **43 checks passed before failure**
   at inventory's top-ranked prediction. Normal traffic, payment end-to-end,
   fallback, fake provider, deduplication, payment recovery and recurrence passed.
   The stack was cleaned up. This is a failed run, not a complete pass.
3. Inventory telemetry readiness was missing from that first verifier: Kafka
   detection could precede the next scrape. The verifier now waits for the
   actual inventory-failure counter increase before inference, records failed
   prediction responses and continues independent scenarios after recovery.
   No model, labels, detector thresholds or expected top-ranked service changed.
4. `.verification/step10-final.json`: the rerun passed 15 checks, then timed out
   waiting for the correlated PaymentFailed record in Event Observer. Backend
   records nevertheless contained five PaymentFailed events and detected the
   payment incident. A later Compose recovery command reported a timeout after
   a long execution gap. Cleanup passed. This run does not resolve the inventory
   question and is not evidence that the publisher or detector is broken.
5. `.verification/step10-clean.json`: a fresh run retains operational event-log
   fields before cleanup on failure, without expanded configuration or secrets.
   Result: **69 checks passed, inventory ranking failed**, and cleanup passed.
   All other scenarios A, B, D, E, F, G, H and I passed, including recovery.
   The inventory response ranked payment-service 0.285 above inventory-service
   0.270 despite real inventory fault evidence. This is an observed prediction
   failure, not an environmental failure.
6. Investigation identified a feature-contract gap: training snapshots include
   related order-failure events, but the live collector previously supplied only
   the chosen incident's event-count feature. A controlled offline diagnostic
   changed the inventory ranking when the omitted, genuinely correlated order
   count was supplied; this diagnostic is not itself a live pass. The collector
   now reads correlation- and time-matched event evidence from the existing
   backend API, deduplicates IDs, preserves the selected incident aggregate and
   labels lookup failures as missing evidence. Twelve new tests cover correct
   collection, unrelated/duplicate/old/future events, service identity, failed
   lookup and malformed API data. The model and dataset were not changed.
   `.verification/step10-release.json` records the rebuilt live rerun.

## Security and cleanup

Working-tree text search checked tracked and non-ignored untracked UTF-8 files
for private keys, provider-token patterns and literal credential assignments.
No matches were found in that scan. This is a heuristic working-tree scan, not
a secret-history audit or dependency vulnerability scan; binary content and Git
history were not scanned. Secret values were not printed.

No tracked `.env`, `node_modules`, `.venv`, `target`, Python bytecode or log output
was found. Ignore rules cover local environment files, dependencies, builds and
`.verification/` reports. Two confirmed-empty pytest cache directories created
by the failed sandbox run were removed. Legitimate dataset/model artifacts were
preserved. Existing Step 9 working-tree changes were retained; no commit or push.

## Fresh Step 9 / Step 2-8 regression results (2026-09-24, post-reboot session)

The Step 10 release run above (`.verification/step10-release.json`) already
completed before this session's regression pass started. This section
records the separate, subsequent re-run of Step 9's own containerized
verification and the Step 2-8 host-process chain, both against a freshly
rebooted machine.

Two real, narrow issues were found and fixed during this pass - neither in
application/detection/ML code:

1. **`verify_step8.py`'s HTTP client timeout was stale.** Its `fetch()`
   helper used a 10s timeout, but ai-service's `/api/ml/root-cause/for-incident/{id}`
   endpoint now makes three sequential HTTP calls (incident lookup,
   Prometheus telemetry, and the Step 10 related-incidents lookup added to
   `evidence.py` for correlation matching), which can legitimately approach
   10s combined. `verify_step10.py` already uses a 15s timeout for the same
   call chain; `verify_step8.py` was simply never updated to match. Fixed by
   raising its timeout to 15s (no assertion changed, no application code
   touched).
2. **The system Python interpreter used to invoke `verify_step5..8.py`
   directly was missing ai-service's dependencies** (httpx, pandas,
   scikit-learn, pydantic, joblib). These scripts `import app.investigation...`/
   `app.ml...` directly (not just via subprocess), so whichever Python runs
   them needs those packages, independent of the ai-service `.venv` used to
   launch the ai-service process itself. This is a pre-existing environment
   assumption of the test harness, not a Step 9/10 code change. Restored by
   installing `ai-service/requirements.txt` into that system Python - an
   environment fix, not a code or test change.

After both fixes, with Docker Desktop and the `monitoring` profile
(Kafka + Prometheus) freshly started:

```powershell
python simulated-services/scripts/verify_step8.py --frontend-port 5174
```

**Result: 252/252 checks passed** - Step 8 (16 checks), Step 7 (20 checks),
Step 6 (5/5 live scenarios), Step 5 (43 checks) and Steps 2-4 (the remainder)
all passed, chained in one run, containers stopped cleanly at the end.

```powershell
python simulated-services/scripts/verify_step9.py --frontend-port 5174
```

**Result: 22/22 checks passed**, including the full containerized
end-to-end scenario: a real forced payment failure was detected from
containerized Kafka events, the ML endpoint correctly identified
`payment-service` (confidence 0.66), the AI investigation agent produced a
structured investigation, both backend and ai-service granted CORS to the
dashboard origin, and the incident resolved after recovery. All ten
containers were torn down cleanly afterward (`docker ps -a` empty).

This also resolves the previously-unresolved item from
[Step 9 results](step-9-verification.md): the `PAYMENT_FAILURE detected for
payment-service` timeout recorded there did not recur in this fresh,
higher-memory run. The evidence there (simultaneous false
`SERVICE_UNAVAILABLE` across independent services under ~1.7-2GB free RAM)
remains a valid diagnosis for *that* run; it is not re-asserted as fixed in
general, only as not reproduced here under better conditions.

## Remaining limits and release gates
- GitHub Actions has not been executed on GitHub runners in this task. Local
  checks do not validate remote runner/cache behavior. Nothing is deployed.
- No paid LLM run, real browser pixel verification, production load benchmark,
  grouped/temporal ML evaluation or GitHub Mermaid rendering was performed.
- Incidents, investigations and simulator business data remain volatile; Kafka
  delivery is best effort. No authentication or automatic remediation exists.
- The backend/AI PromQL selects the host-gateway scrape job even in Docker.
  The suite verifies that path and the additional Docker-name job separately.
- Related backend event counts remain limited by retained event rows and the
  selected incident window; they are not a complete Kafka history.
- The model's small row-level dataset can share correlated fault snapshots
  between train/test splits. Its recorded 1.00 score is not production accuracy.

See [CV/interview notes](cv-project-description.md) for truthful explanations of
the implementation, decisions and limitations.
