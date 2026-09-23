# Frontend

React + TypeScript + Vite incident investigation dashboard (Step 8). It
calls the real Java backend (Step 5 incident API) and the real Python AI
service (Step 6 ML root-cause prediction, Step 7 investigation agent) -
there is no mock/demo data in the running application. See
[../docs/architecture.md](../docs/architecture.md) for the overall picture.

## Run

Needs the backend and AI service already running (see the root README for
how to start the whole stack). From this directory (Node 22.12+ and npm
required):

```powershell
npm.cmd ci
npm.cmd run dev
```

Open http://127.0.0.1:5173.

By default the dashboard calls the backend at `http://127.0.0.1:8081` and
the AI service at `http://127.0.0.1:8000` (Prometheus at
`http://127.0.0.1:9090` for the System Status panel only). Copy
`.env.example` to `.env.local` to override any of these - none are secrets,
just local addresses; see that file. The backend's own default port is
8080, so set `VITE_BACKEND_URL`/`SERVER_PORT` to match whichever port your
backend actually runs on.

## Build and test

```powershell
npm.cmd run build     # tsc --noEmit, then vite build -> dist/
npm.cmd run test      # vitest (jsdom, real component behavior, mocked fetch)
npm.cmd run preview   # serves the production build at http://127.0.0.1:4173
```

On macOS/Linux use `npm` instead of `npm.cmd`.

## CORS

The backend (`backend/src/main/java/.../web/WebConfig.java`,
`app.cors.allowed-origins`) and the AI service (`ai-service/app/main.py`,
`CORS_ALLOWED_ORIGINS`) each allow only `http://127.0.0.1:5173` and
`http://localhost:5173` (the Vite dev origins) on `/api/**`, GET/POST only -
no wildcard. Prometheus needs `--web.cors.origin` set for the System Status
panel's direct browser check (see
`simulated-services/docker-compose.yml`); this is the only reason the
dashboard talks to Prometheus at all.

## Structure

```
src/
  api/          fetch wrappers - one module per backend area (incidents,
                rootCause, investigations, systemStatus), all URLs built from
                api/config.ts (VITE_BACKEND_URL / VITE_AI_SERVICE_URL /
                VITE_PROMETHEUS_URL), never hard-coded in components.
  types/        TypeScript interfaces matching the real backend JSON exactly
                (incident.ts mirrors the Java Incident record's camelCase
                fields; rootCause.ts/investigation.ts mirror ai-service's
                pydantic models' snake_case fields).
  hooks/        useAsync (shared fetch-on-mount state machine), plus
                useIncidents/useIncident/useRootCause (fetch-on-mount) and
                useInvestigation (manually triggered by the Investigate
                button) and useSystemStatus (polled).
  components/   IncidentList, IncidentCard, IncidentDetail, EvidencePanel,
                RootCausePanel, InvestigationPanel, Timeline,
                SeverityBadge/StatusBadge/EvidenceTypeBadge,
                ProbabilityBar, SystemStatusBar, LoadingState/ErrorState/
                EmptyState.
  pages/        Dashboard.tsx - the one page, list + detail layout.
  lib/          small pure helpers (time.ts).
  test/         Vitest setup, shared fixtures and a fetch-mocking helper.
```

No router is used - this is a single list/detail dashboard, not a
multi-page app, so adding one would be unused complexity. No authentication
is implemented (see docs/architecture.md - not in scope for this step).
