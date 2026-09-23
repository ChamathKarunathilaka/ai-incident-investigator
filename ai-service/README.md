# AI service

Python 3.12+ / FastAPI / Uvicorn. Step 6 adds a deterministic, classical ML
baseline (scikit-learn) that predicts an incident's likely root-cause
service; see [../docs/ml-root-cause.md](../docs/ml-root-cause.md) for the
full design, feature schema, training pipeline and limitations.

## Run

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python`.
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

app/main.py creates FastAPI and registers the health and ML routers.
app/api/health.py owns the health endpoint. app/api/ml_root_cause.py owns the
prediction endpoint and its request/response models. app/ml/schema.py is the
single source of truth for the feature contract shared by dataset
generation, training and prediction; app/ml/model.py loads the trained
artifact and serves predictions. data/ holds the generated training dataset;
models/ holds the trained artifact and its metadata; scripts/ holds the
dataset-generation and training CLIs; tests/ holds the pytest suite.
requirements.txt pins the resolved runtime environment, including transitive
dependencies. Check consistency with `python -m pip check` using the venv.

Future LLM/investigation modules (Step 7) will live here when implemented.
No database connection exists today; the trained model is a file artifact.
