# AI service

Python 3.12+ / FastAPI / Uvicorn. Step 6 adds a deterministic, classical ML
baseline (scikit-learn) that predicts an incident's likely root-cause
service; see [../docs/ml-root-cause.md](../docs/ml-root-cause.md) for the
full design, feature schema, training pipeline and limitations. Step 7 adds
an LLM-backed investigation agent that gathers an incident's evidence plus
the Step 6 prediction and produces a structured, evidence-cited
investigation (with a deterministic non-LLM fallback when no API key is
configured or the LLM call fails); see
[../docs/ai-investigation.md](../docs/ai-investigation.md).

## Run

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:BACKEND_BASE_URL = "http://127.0.0.1:8081"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python`.
Set `BACKEND_BASE_URL=http://127.0.0.1:8081` in the Unix shell before Uvicorn.
No activation or PowerShell execution-policy change is necessary.

GET http://127.0.0.1:8000/health returns HTTP 200:
`{"status":"UP","service":"ai-service"}`.
Generated API documentation is at http://127.0.0.1:8000/docs.
Change the listening port with Uvicorn's --port option; no .env file is required.

POST http://127.0.0.1:8000/api/ml/root-cause/predict accepts structured
incident/evidence features and returns the trained model's own ranked
root-cause probabilities; it returns HTTP 503 until a model has been trained
(see below). Full request/response examples are in
[../docs/ml-root-cause.md](../docs/ml-root-cause.md).

POST http://127.0.0.1:8000/api/investigations accepts `{"incident_id": "..."}`,
fetches that incident from the Java backend (`BACKEND_BASE_URL`, default
`http://127.0.0.1:8080` only when unset; use 8081 for this project), gathers Prometheus telemetry and the Step 6
prediction, and returns a structured investigation - `generated_by: "llm"`
when `LLM_API_KEY` is configured and the call succeeds, `generated_by:
"fallback"` otherwise (no API key is required to run this service). Copy
`.env.example` to `.env` for local secrets; see
[../docs/ai-investigation.md](../docs/ai-investigation.md) for the full
schema and configuration.

## Train the root-cause model

```powershell
.\.venv\Scripts\python.exe scripts\generate_dataset.py   # live capture; needs Kafka+Prometheus+simulators, see docs
.\.venv\Scripts\python.exe scripts\train_model.py         # writes models/root_cause_model.joblib + model_metadata.json
```

The API loads the saved artifact once at first use; it is never retrained at
request time. Run `.\.venv\Scripts\python.exe -m pytest tests -q` for the
unit/integration test suite (no live infrastructure required), and
`python ../simulated-services/scripts/verify_step6.py` from the repository
root for live end-to-end verification.

## Structure

app/main.py creates FastAPI and registers the health, ML and investigation
routers. app/api/health.py owns the health endpoint. app/api/ml_root_cause.py
owns the Step 6 prediction endpoint. app/ml/schema.py is the single source
of truth for the ML feature contract shared by dataset generation, training
and prediction; app/ml/model.py loads the trained artifact and serves
predictions. data/ holds the generated training dataset; models/ holds the
trained artifact and its metadata; scripts/ holds the dataset-generation and
training CLIs; tests/ holds the pytest suite.

app/api/investigations.py owns the Step 7 endpoints. app/investigation/
holds the agent itself: schema.py (incident DTO + investigation schema),
incident_client.py/telemetry.py/ml_bridge.py (the controlled evidence
tools), evidence.py (the collector that calls them), prompt.py (prompt
construction and response parsing), llm.py (the LLMProvider abstraction and
its OpenAI/fake/null implementations), fallback.py (the deterministic
non-LLM investigation), service.py (orchestration) and store.py (the
profile-selected investigation store).

requirements.txt pins the resolved runtime environment, including transitive
dependencies. Check consistency with `python -m pip check` using the venv.
The trained model remains a file artifact. Investigations use an in-memory
store by default. Set `INVESTIGATION_STORE=postgres` and the `POSTGRES_*`
connection variables in `.env.example` to retain results across restarts.
The backend's `postgres` profile must run Flyway migrations first and persist
the incident, because the investigation table references its incident ID.
The service stores validated investigation JSON, not raw prompts or API keys.
The incident prediction endpoint remains live. To save its exact model output
and input features, use `POST /api/ml/root-cause/for-incident/{id}/record`;
read it later at `GET /api/ml/root-cause/predictions/{prediction_id}`.
Prediction storage follows `INVESTIGATION_STORE` unless `PREDICTION_STORE`
is set separately.

## Docker (Step 9)

```powershell
docker build -t ai-investigator/ai-service .
docker run --rm -p 8000:8000 -e BACKEND_BASE_URL=http://host.docker.internal:8081 ai-investigator/ai-service
```

`Dockerfile` is single-stage (`python:3.12-slim` - pip installs published
wheels, so a build stage saves nothing here), non-root user, and bakes in
the *committed* `data/` and `models/` artifacts (see
[../docs/ml-root-cause.md](../docs/ml-root-cause.md)), so predictions work
immediately without training first. `LLM_API_KEY` is never baked into the
image - pass it as `-e LLM_API_KEY=...` (or leave it unset for the
deterministic fallback). Normally run as part of the full stack instead of
standalone - see [../docs/docker-ci-cd.md](../docs/docker-ci-cd.md) and
`../simulated-services/docker-compose.yml`'s `full-stack` profile.
