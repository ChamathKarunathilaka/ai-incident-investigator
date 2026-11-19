# ML root-cause prediction - Step 6

Step 5 detects *that* an incident is happening (and where its symptoms show
up). Step 6 adds a deterministic, classical ML baseline that predicts *which
service actually caused it* - because the service showing symptoms
(`affected_service`) is not always the service that is actually broken. Step
7 now provides evidence-grounded AI investigation, and Step 8 displays both
outputs. The classifier itself uses no LLM or deep-learning framework.

```text
Step 5  ->  Incident (type, affected service, evidence)
Step 6  ->  ML root-cause prediction: which SERVICE most likely caused it (this step)
Step 7  ->  AI investigation agent, multi-source reasoning (implemented)
```

This step lives entirely in `ai-service/` (Python/FastAPI) and does not
modify the Java backend. The two are integrated only through a clean HTTP
boundary: a caller (the Step 5 backend, a human investigator, or
`verify_step6.py`) computes the same telemetry/evidence features the backend
already collects and POSTs them to `ai-service`. Wiring the Java
`IncidentDetectionEngine` to call this endpoint automatically is left as
future work rather than done here, per the instruction not to force a large
architectural change onto Step 5's working detector.

## Why root cause is not the same question as "which incident fired"

The worked example that motivated this step: an `ORDER_FAILURE` incident can
be *caused by* order-service itself, or it can be a downstream symptom of
payment-service or inventory-service failing. `affected_service` alone
cannot distinguish these; the surrounding telemetry (is payment actually
erroring? is inventory actually erroring? is order-service itself
unavailable?) can. That is exactly what the classifier is trained to weigh.

## Architecture

```mermaid
flowchart TD
    Data["scripts/generate_dataset.py"] -->|real Prometheus + Kafka telemetry, controlled scenarios| CSV["data/root_cause_dataset.csv"]
    CSV --> Train["scripts/train_model.py"]
    Train -->|joblib| Artifact["models/root_cause_model.joblib + model_metadata.json"]
    Artifact --> API["POST /api/ml/root-cause/predict"]
    Caller["Backend / investigator / verify_step6.py"] -->|structured features| API
    API --> Response["ranked candidates + probabilities + supporting_features"]
```

`app/ml/schema.py` is the single source of truth for the feature contract:
column names, order and categorical vocabularies. Dataset generation,
training and the prediction API all import from it, so there is exactly one
place that defines "what a feature vector looks like" - the same
transformation (a `sklearn.compose.ColumnTransformer` inside the saved
pipeline) is used for training and for every prediction.

## ML approach

**Algorithm: `RandomForestClassifier`** (scikit-learn), not
`LogisticRegression`. Reasons:

- The detection rules this dataset is grounded in (`backend`'s
  `DetectionRules`) are themselves threshold/step-function rules (e.g. "error
  rate `>` 0.2"), which a tree ensemble represents natively; logistic
  regression would need explicit feature engineering (bucketing/interactions)
  to capture the same thresholds.
- No feature scaling/normalization step is required - the raw counts,
  rates and millisecond latencies here span very different ranges.
- `feature_importances_` gives a direct, free explainability signal (see
  below) without an extra library such as SHAP.
- Robust to the modest, imbalanced dataset size this step produces (see
  Limitations) via `class_weight="balanced"` and a bounded `max_depth=8` to
  reduce overfitting on a small number of examples per class.

No TensorFlow, PyTorch, LLM or LangChain is used, per the Step 6 scope.

## Dataset generation

`ai-service/scripts/generate_dataset.py` is a live-capture pipeline, not a
random-data generator. It:

1. Starts the real four simulators and Event Observer (the same jars Step 2/5
   verification uses) against the real Kafka and Prometheus containers.
2. Drives the *same* controlled-failure mechanisms already in the project:
   `simulation.force-failure`/`simulation.latency-ms` on payment-service
   (Step 2), and ordering a quantity that exceeds inventory stock (Step 2),
   and stopping a simulator process entirely (Step 5's `SERVICE_UNAVAILABLE`
   mechanism).
3. For each scenario, repeatedly (a) drives a little traffic, (b) waits, and
   (c) takes a real feature snapshot: the exact PromQL
   `PrometheusTelemetry.java` uses (request count / 5xx count / duration sum
   per service over a rolling window, `up`, and
   `simulation_orders_downstream_failures_total`), plus Kafka-derived failure
   counts parsed from Event Observer's own structured JSON logs
   (`operation=EVENT_RECEIVED`, the same technique
   `simulated-services/scripts/verify_step5.py` already uses to assert event
   delivery).
4. Labels every row with the **known injected** root-cause service - the
   fault the scenario actually introduced, not a guess.

One live snapshot is written as **multiple rows** when more than one
`incident_type`/`affected_service` combination would realistically be open at
that moment (e.g. a payment force-failure scenario is simultaneously a real
`PAYMENT_FAILURE` at payment-service and a real `ORDER_FAILURE` at
order-service - the exact worked example from the top of this document). Both
rows share the same real telemetry and the same true label
(`payment-service`), which is what teaches the model that the symptom
location and the root-cause location can differ. This is not target leakage:
the rows differ in what a real caller would be investigating
(`incident_type`/`affected_service`), not in the answer.

Scenarios and the class they represent:

| Scenario | Mechanism | Root-cause label |
| --- | --- | --- |
| Payment forced failure | `simulation.force-failure=true` | `payment-service` |
| Payment elevated latency | `simulation.latency-ms=900` | `payment-service` |
| Payment latency high enough to time out order-service's downstream call | `simulation.latency-ms=2200` (> order-service's 1500ms read timeout) | `payment-service` |
| Inventory reservation exhaustion | order quantity (10,000) exceeds stock | `inventory-service` |
| order-service unavailable | process stopped | `order-service` |
| user-service unavailable | process stopped | `user-service` |

**Reproducibility of generation**: the *procedure* is fixed code with
`random.seed(42)` for the traffic-jitter decisions it makes. The *captured
values* will still differ between runs because this is real telemetry from a
live system responding to real HTTP calls, not values resampled from a fixed
distribution - that live-ness is the entire point of generating training
data this way instead of inventing arbitrary numbers. **Training on a given
CSV is bit-for-bit reproducible** (`random_state=42` for both the split and
the classifier).

## Feature schema

Defined once in `ai-service/app/ml/schema.py`.

**Categorical** (one-hot encoded inside the pipeline):

| Feature | Values | Meaning |
| --- | --- | --- |
| `incident_type` | the 7 `Incident.Type` values from backend's `Incident.java` | which detection rule is currently being investigated |
| `affected_service` | the 4 simulated services | where the *symptom* was observed - not necessarily the cause |
| `downstream_service` | `payment-service` / `inventory-service` / `none` | set only for `DOWNSTREAM_FAILURE`, mirrors `Incident.downstreamService` |

**Numeric** (passed through unscaled - see algorithm choice above):

| Feature | Meaning |
| --- | --- |
| `{user,order,payment,inventory}_available` | 1 if Prometheus's `up` reports the service reachable, else 0 |
| `{service}_request_count` | HTTP requests to that service over the rolling window (excludes `/actuator/*`) |
| `{service}_error_rate` | fraction of those requests returning 5xx |
| `{service}_latency_ms` | mean HTTP response duration over the window, in milliseconds |
| `payment_failure_event_count` | count of Kafka `PaymentFailed` events in the window |
| `inventory_failure_event_count` | count of Kafka `InventoryReservationFailed` events in the window |
| `order_failure_event_count` | count of Kafka `OrderRejected` + `OrderReviewRequired` events in the window |
| `downstream_payment_failure_count` | order-service's downstream-failure counter attributed to payment-service |
| `downstream_inventory_failure_count` | order-service's downstream-failure counter attributed to inventory-service |

**Target**: `root_cause_service` - one of `user-service`, `order-service`,
`payment-service`, `inventory-service` (the only four services the simulated
architecture can attribute a root cause to; a fifth "unknown" class was not
included because no controlled scenario produces one without inventing an
unrelated situation).

**No explicit target column in the inputs**: nothing in the numeric/categorical features literally states
the label. `affected_service` deliberately does *not* always equal
`root_cause_service` in the training data (see the worked example above) -
if it always did, the classifier could trivially copy that one field and the
evaluation below would show a misleadingly perfect, meaningless result.
However, the split is by row, not by independent capture run: correlated
snapshots can cross train/test boundaries. This leakage risk remains; use
grouped or temporal splits and new independent runs before claiming generalization.

## Training and evaluation

`ai-service/scripts/train_model.py`:

1. Loads `data/root_cause_dataset.csv`.
2. Splits `train_test_split(test_size=0.25, random_state=42, stratify=...)`.
3. Fits the pipeline on the training split, evaluates on the held-out test
   split with `sklearn.metrics.classification_report` (precision/recall/F1
   per class, macro and weighted averages, accuracy) and a confusion matrix.
4. Refits an identical pipeline (same hyperparameters, same `random_state`)
   on **100% of the dataset** and saves *that* as the deployed artifact -
   standard practice for a small dataset, so the held-out numbers below
   describe this row-level split only, not independent-run or production
   generalization, while the shipped model benefits from every labeled
   example. This trade-off is recorded in `model_metadata.json`'s `note`
   field, not hidden.
5. Saves `models/root_cause_model.joblib` (the fitted pipeline) and
   `models/model_metadata.json` (version, hyperparameters, feature schema,
   class counts, and the full held-out evaluation report).

**Exact dataset size, class counts and metrics from the run performed for
this project are reported in the "Live results" section below** (do not
trust a stale copy of this file over `models/model_metadata.json`, which is
regenerated by every training run).

## Model artifact and loading

`app/ml/model.py`'s `RootCausePredictor` loads
`models/root_cause_model.joblib` and `models/model_metadata.json` **once**,
lazily, on first use, and reuses them for every subsequent request - the
model is never retrained at API request time. If the artifact is missing
(never trained, or deleted), `predict()` raises `ModelNotAvailableError`,
which the API turns into an HTTP 503 naming the exact command to fix it.

## API

`POST /api/ml/root-cause/predict`

Request (all `features` fields optional; see schema table above for
defaults):

```json
{
  "incident_type": "ORDER_FAILURE",
  "affected_service": "order-service",
  "downstream_service": null,
  "features": {
    "order_failure_event_count": 8,
    "payment_failure_event_count": 7,
    "inventory_failure_event_count": 0,
    "payment_latency_ms": 1450,
    "inventory_latency_ms": 180,
    "payment_error_rate": 0.7,
    "inventory_error_rate": 0.0
  }
}
```

Response:

```json
{
  "model_version": "rf-baseline-1.0.0",
  "prediction": { "root_cause": "payment-service", "confidence": 0.82 },
  "ranked_candidates": [
    { "service": "payment-service", "probability": 0.82 },
    { "service": "inventory-service", "probability": 0.11 },
    { "service": "order-service", "probability": 0.07 },
    { "service": "user-service", "probability": 0.00 }
  ],
  "supporting_features": [
    { "feature": "payment_failure_event_count", "importance": 0.1932 },
    { "feature": "payment_error_rate", "importance": 0.1587 }
  ],
  "disclaimer": "Ranked by a classical ML model trained on simulated controlled-failure scenarios. This reflects learned correlation, not a proof of causality; deeper multi-source investigation is Step 7."
}
```

`prediction.confidence` and every `ranked_candidates[].probability` are the
trained pipeline's own `predict_proba` output - nothing in this response is
hard-coded. `incident_type`/`affected_service`/`downstream_service` are
validated against the exact enums in `app/ml/schema.py` (a `Literal` type),
so an unknown value is a 422 from FastAPI/Pydantic, not a silent guess.
Extra/unexpected JSON fields are also rejected (422). A missing model is a
503, not a fabricated response.

For a detected incident, `GET /api/ml/root-cause/for-incident/{id}` still
computes a fresh prediction from current evidence without writing data.
`POST /api/ml/root-cause/for-incident/{id}/record` computes the same result
and saves a snapshot with a new `prediction_id`, the model version, the
features actually used, and the full ranked response. Retrieve that exact
snapshot with `GET /api/ml/root-cause/predictions/{prediction_id}`. This
separates live prediction from historical evidence: a later model or telemetry
change does not rewrite a saved result. The store follows
`INVESTIGATION_STORE` by default (`memory` or `postgres`); set
`PREDICTION_STORE` to override it. PostgreSQL mode requires the backend's
`postgres` profile to have migrated and persisted the incident first.

## Explainability

`supporting_features` reports the trained `RandomForestClassifier`'s own
**global** `feature_importances_`, folded back from the pipeline's one-hot
encoded columns to the semantic feature name (e.g. all `incident_type_*`
one-hot columns are summed back into one `incident_type` entry). This is the
same list on every response for a given trained model - it explains what the
model learned to weigh in general, **not** a per-request causal explanation
of that specific prediction (no SHAP/LIME local-explanation library is used,
to avoid an extra heavy dependency for this baseline). The API's
`disclaimer` field says this explicitly: correlation learned from simulated
scenarios, not proof of causality.

## Testing

`ai-service/tests/` (run with `pytest` from `ai-service/`, no live infra
required):

- `test_schema.py` - feature ordering, defaults, target-column exclusion.
- `test_training_pipeline.py` - the pipeline fits, `predict_proba` sums to 1,
  it actually learns a fixture's pattern (not just "runs without error"), and
  identical `random_state` gives bit-for-bit identical predictions.
- `test_model.py` - missing-artifact error path, predictions on a
  fixture-trained model, probability/ranking invariants, `reload()`, and that
  `supporting_features` names are semantic (no leaked one-hot column names).
- `test_api.py` - FastAPI `TestClient` against the real endpoint with
  `app.dependency_overrides`: 503 with no model, 422 for an unknown
  `incident_type`/`affected_service`/out-of-range feature/unexpected field,
  200 with a valid ranked response, defaults applied when `features` is
  omitted.
- `test_dataset_generation.py` - the pure parts of
  `scripts/generate_dataset.py` (Event Observer log window parsing, CSV row
  writing) without needing live Kafka/Prometheus/JVMs.

## Live verification

`simulated-services/scripts/verify_step6.py` (needs Kafka + Prometheus
already running, the 5 simulator/observer jars built, and a trained model
artifact):

1. Starts the simulators, Event Observer and the ai-service FastAPI app.
2. Confirms normal traffic produces no failure signal.
3. Injects each controlled scenario from the dataset-generation table above,
   captures a *real* feature snapshot with the same code path
   `generate_dataset.py` used to build the training data, and sends it to
   `POST /api/ml/root-cause/predict` - deliberately phrased as the
   **indirect symptom** where one exists (e.g. investigating a payment
   force-failure via the `ORDER_FAILURE` incident type, not `PAYMENT_FAILURE`
   directly), to test whether the model can tell symptom from cause.
4. Asserts response shape (4 ranked candidates, valid probabilities summing
   to 1, sorted, explainability present) and that the **known injected root
   cause is among the ranked candidates**, and reports whether it was ranked
   #1 (top-1 accuracy across the live scenarios) - it does not require every
   scenario to be ranked #1 to pass; it reports the true result.
5. By default then runs `verify_step5.py`, which itself re-verifies Steps 4/3/2.

See "Live results" below for the actual run's numbers.

## Limitations (read before trusting this for anything real)

- **Dataset size is small.** This is a baseline trained on live-captured
  telemetry from a handful of controlled scenario runs, not a large
  production dataset - see "Live results" for the exact count. Metrics
  computed on a small held-out split have wide uncertainty; treat them as
  directional, not a guarantee.
- **Class imbalance.** payment-service scenarios (three variants) naturally
  produce more rows than the single-variant classes; `class_weight="balanced"`
  compensates during training but does not manufacture missing data.
- The four classes are exactly the four simulated services; a real system
  with more services or infrastructure-level root causes (e.g. the network,
  the broker, the database) is out of scope for this simulated environment.
- Global (not per-prediction/local) explainability only.
- No authentication on the endpoint, consistent with the rest of this
  project's current stage.
- Correlation, not causation: a high `payment_error_rate` predicting
  `payment-service` is a learned pattern from these specific scenarios, not a
  formal causal proof. Step 7's deeper multi-source investigation is where
  that reasoning is expected to live.
- The model does not call live Prometheus/Kafka itself at prediction time;
  direct `/predict` callers supply computed features. The implemented
  `/for-incident/{id}` endpoint and investigation evidence collector now
  gather incident evidence and Prometheus features automatically.

## Reproducing Step 6

All commands from the repository root unless noted; PowerShell syntax.

```powershell
# 1. Infra (same as Step 5)
cd simulated-services
docker compose --profile monitoring up -d
cd ..

# 2. Build the jars generate_dataset.py / verify_step6.py drive
mvn -q -f simulated-services/user-service/pom.xml -DskipTests package
mvn -q -f simulated-services/order-service/pom.xml -DskipTests package
mvn -q -f simulated-services/payment-service/pom.xml -DskipTests package
mvn -q -f simulated-services/inventory-service/pom.xml -DskipTests package
mvn -q -f simulated-services/event-observer/pom.xml -DskipTests package

# 3. ai-service Python environment
cd ai-service
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 4. Generate the labeled dataset (live capture, several minutes)
.\.venv\Scripts\python.exe scripts\generate_dataset.py

# 5. Train and evaluate
.\.venv\Scripts\python.exe scripts\train_model.py

# 6. Unit/integration tests (no live infra needed)
.\.venv\Scripts\python.exe -m pytest tests -q

# 7. Start the API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 8. Call it (separate terminal)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/ml/root-cause/predict `
  -ContentType "application/json" -Body '{"incident_type":"ORDER_FAILURE","affected_service":"order-service","features":{"payment_failure_event_count":7,"payment_error_rate":0.7,"payment_latency_ms":1450}}'

# 9. Live end-to-end verification (from repository root; also re-verifies Steps 2-5)
cd ..
python simulated-services/scripts/verify_step6.py
```

On macOS/Linux use `python3`/`.venv/bin/python` and `mvn` in place of the
Windows paths above.

## Live results (this project's actual run, 2026-09-23)

**Dataset** (`ai-service/scripts/generate_dataset.py` against real Kafka +
Prometheus + the four simulators): **96 rows**, split by root cause as
`payment-service` 48, `inventory-service` 24, `order-service` 12,
`user-service` 12 (payment-service has three scenario variants - force
failure, latency, timeout - the others have one each, hence the imbalance
described in Limitations). Grouped feature means confirm the classes are
genuinely, non-trivially separated in the captured telemetry, e.g.
`payment_latency_ms` averages 1005ms for payment-service rows vs 0 for every
other class, `inventory_failure_event_count` averages 5.5 for
inventory-service rows vs 0 elsewhere, and `order_available`/`user_available`
are 0 only for their own unavailability rows.

**Training** (`ai-service/scripts/train_model.py`, `random_state=42`,
72 train / 24 test, stratified): **held-out accuracy 1.00, macro F1 1.00**,
every per-class precision/recall/F1 = 1.00, confusion matrix diagonal with
zero off-diagonal entries. Full report saved in
`ai-service/models/model_metadata.json`.

Read this honestly, not as "the model is production-ready": with only 96
rows spread over four classes, and because each controlled scenario in this
simulated environment predominantly perturbs a distinct, mostly non-overlapping
group of features (payment scenarios move latency/downstream-payment-failure
signals, inventory scenarios move inventory-failure signals, and the two
unavailability scenarios are each a single boolean flag going to zero), this
dataset is close to linearly separable by construction. Perfect held-out
accuracy here reflects that these six controlled scenarios are cleanly
distinguishable given the model's features, not a general claim that
real-world root-cause attribution is this easy - real incidents routinely
have overlapping, noisier, or simultaneous multi-service degradation that
this baseline was never trained or tested on.

**Example real prediction** (from the running API, model artifact from the
run above - not hand-picked or edited): a request phrased exactly like the
worked example at the top of this document (`incident_type=ORDER_FAILURE`,
`affected_service=order-service`, with payment failure/latency/error-rate
evidence and near-zero inventory evidence) returned:

```json
{
  "prediction": { "root_cause": "payment-service", "confidence": 0.685 },
  "ranked_candidates": [
    { "service": "payment-service", "probability": 0.685 },
    { "service": "order-service", "probability": 0.15 },
    { "service": "inventory-service", "probability": 0.135 },
    { "service": "user-service", "probability": 0.03 }
  ]
}
```

The model correctly looked past the `ORDER_FAILURE`/`order-service` framing
of the question and attributed the incident to payment-service from the
evidence alone.

**Live verification** (`simulated-services/scripts/verify_step6.py`, real
running services + real trained model, **38 checks, all passed**): **5/5
live scenarios correctly ranked the known injected root cause #1**,
including the two deliberately indirect cases (investigating a payment
force-failure through the `ORDER_FAILURE` symptom: predicted `payment-service`
at confidence 0.57; investigating inventory exhaustion through the
`ORDER_FAILURE` symptom: predicted `inventory-service` at confidence 0.565).
The two direct `SERVICE_UNAVAILABLE` cases were predicted with higher
confidence (0.785 and 1.0), as expected since a service's own availability
flag going to zero is a very strong, unambiguous signal. The chained
regression run then re-verified **Step 5 (43 checks), Step 4 (51 checks),
Step 3 (41 checks) and Step 2 (33 checks) - all passed**, and the Compose
stack was brought down cleanly at the end.

The final suite checks payment and inventory top-ranked predictions through `/api/ml/root-cause/for-incident/{id}` against real incident evidence. The committed model and dataset are preserved. See [final verification](step-10-verification.md).
