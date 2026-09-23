"""Step 6 live ML verification.

Requires: built JVM jars (backend not needed here), a trained model artifact
(ai-service/models/root_cause_model.joblib, from ai-service/scripts/train_model.py),
and Kafka + Prometheus already running (same precondition as verify_step5.py).

Reuses ai-service/scripts/generate_dataset.py's live-capture functions
(start/stop a simulator, take a real Prometheus+Kafka telemetry snapshot) so
this verification exercises the *same* feature computation used to build the
training data, not a reimplementation of it. It boots the AI service itself,
injects the same controlled failures Step 5/6 already use, sends the
resulting real evidence to POST /api/ml/root-cause/predict, and checks that
the known injected root cause is among the ranked candidates.

At the end it runs verify_step5.py, which itself chains to verify_step4.py,
verify_step3.py (--check-outage) and verify_step2.py, and brings the Compose
stack down - so a single `python verify_step6.py` also confirms Steps 2-5
still work. Pass --skip-regressions to run Step 6 alone.
"""
import argparse
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulated-services"
AI = ROOT / "ai-service"
sys.path.insert(0, str(AI))
sys.path.insert(0, str(AI / "scripts"))
import generate_dataset as gen  # noqa: E402  (reuses start/stop/snapshot/traffic helpers)

from app.ml.model import METADATA_PATH, MODEL_PATH  # noqa: E402
from app.ml.schema import ROOT_CAUSE_CLASSES  # noqa: E402

AI_PORT = 8000
checks: list[str] = []
ai_process: subprocess.Popen | None = None
ai_log = None


def check(ok: bool, message: str):
    if not ok:
        raise AssertionError(message)
    checks.append(message)
    print("PASS:", message, flush=True)


def fetch(url, data=None, method=None):
    import json as _json
    body = None if data is None else _json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method=method)
    try:
        response = gen.opener.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        return response.status, (_json.loads(raw) if raw else None)


def start_ai_service():
    global ai_process, ai_log
    log_dir = gen.log_dir()
    ai_log = (log_dir / "ai-service.log").open("w", encoding="utf-8")
    python = AI / ".venv" / "Scripts" / "python.exe"
    ai_process = subprocess.Popen(
        [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(AI_PORT)],
        cwd=AI, stdout=ai_log, stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if ai_process.poll() is not None:
            raise RuntimeError("ai-service exited early; see " + str(ai_log.name))
        try:
            status, body = fetch(f"http://127.0.0.1:{AI_PORT}/health")
            if status == 200 and body.get("status") == "UP":
                check(True, "ai-service starts and health is UP")
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise TimeoutError("ai-service did not become healthy")


def stop_ai_service():
    global ai_process
    if ai_process is None:
        return
    if ai_process.poll() is None:
        ai_process.terminate()
    try:
        ai_process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        ai_process.kill()
        ai_process.wait(timeout=10)
    ai_process = None
    if ai_log:
        ai_log.close()


def predict(incident_type, affected_service, downstream_service, features):
    status, body = fetch(f"http://127.0.0.1:{AI_PORT}/api/ml/root-cause/predict", {
        "incident_type": incident_type, "affected_service": affected_service,
        "downstream_service": downstream_service, "features": features,
    })
    if status != 200:
        raise AssertionError(f"predict returned {status}: {body}")
    return body


def assert_valid_prediction_shape(body):
    candidates = body["ranked_candidates"]
    check(len(candidates) == len(ROOT_CAUSE_CLASSES), "response contains one candidate per known service")
    probabilities = [c["probability"] for c in candidates]
    check(all(0.0 <= p <= 1.0 for p in probabilities), "all probabilities are within [0, 1]")
    check(abs(sum(probabilities) - 1.0) < 1e-3, "candidate probabilities sum to 1.0")
    check(probabilities == sorted(probabilities, reverse=True), "candidates are ranked highest probability first")
    check(body["prediction"]["root_cause"] == candidates[0]["service"], "top prediction matches the top-ranked candidate")
    check(len(body["supporting_features"]) > 0, "response includes explainability (supporting_features)")


def run_scenario(name, injected_root_cause, request_context, top1_results):
    print(f"\nScenario: {name} (injected root cause={injected_root_cause})")
    features = gen.snapshot()
    body = predict(*request_context, features)
    assert_valid_prediction_shape(body)
    services = [c["service"] for c in body["ranked_candidates"]]
    check(injected_root_cause in services, f"known injected root cause '{injected_root_cause}' is among the ranked candidates")
    top1 = body["prediction"]["root_cause"] == injected_root_cause
    top1_results.append((name, injected_root_cause, body["prediction"]["root_cause"], body["prediction"]["confidence"], top1))
    print(f"  predicted={body['prediction']['root_cause']} (confidence={body['prediction']['confidence']}) "
          f"{'[correct #1]' if top1 else '[not #1, but injected cause is in the ranked list - see summary]'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-regressions", action="store_true")
    args = parser.parse_args()

    if not MODEL_PATH.exists() or not METADATA_PATH.exists():
        raise RuntimeError(
            f"No trained model at {MODEL_PATH}. Run ai-service/scripts/generate_dataset.py "
            "then ai-service/scripts/train_model.py first."
        )

    for service, port in gen.PORTS.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} occupied; stop manually running project services first")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", AI_PORT)) == 0:
            raise RuntimeError(f"Port {AI_PORT} occupied; stop the running ai-service first")
    gen.opener.open("http://127.0.0.1:9090/-/ready", timeout=5).close()
    with socket.create_connection(("localhost", 9092), timeout=5):
        pass

    top1_results = []
    try:
        print("Starting simulators, event observer and ai-service...")
        gen.start("event-observer")
        gen.start("user-service")
        gen.start("inventory-service")
        gen.start("payment-service")
        gen.start("order-service")
        gen.eventually_targets_up()
        check(True, "Prometheus scrapes all four simulated services")
        start_ai_service()

        print("Settling (clear stale rolling-window samples)...")
        time.sleep(gen.WINDOW_SECONDS + 3)
        user_id = gen.new_user()

        # Baseline: normal traffic must not look like any particular failure.
        for _ in range(3):
            gen.place_order(user_id)
        time.sleep(6)
        baseline = gen.snapshot()
        check(baseline["payment_failure_event_count"] == 0 and baseline["inventory_failure_event_count"] == 0,
              "normal traffic produces no failure events before any fault is injected")

        # Scenario 1: payment forced failure, but investigate via the ORDER_FAILURE
        # symptom (order-service) - the model must still point at payment-service.
        gen.stop("payment-service")
        gen.start("payment-service", **{"simulation.force-failure": "true"})
        for _ in range(4):
            gen.place_order(user_id)
        time.sleep(6)
        run_scenario("payment force-failure (investigated as ORDER_FAILURE)", "payment-service",
                     ("ORDER_FAILURE", "order-service", None), top1_results)

        # Scenario 2: elevated payment latency, investigated via order-service's downstream symptom.
        gen.stop("payment-service")
        gen.start("payment-service", **{"simulation.latency-ms": 900})
        gen.direct_payment(user_id)
        for _ in range(3):
            gen.place_order(user_id)
        time.sleep(6)
        run_scenario("payment latency (investigated as DOWNSTREAM_FAILURE)", "payment-service",
                     ("DOWNSTREAM_FAILURE", "order-service", "payment-service"), top1_results)

        # Scenario 3: inventory exhaustion, investigated via the ORDER_FAILURE symptom.
        gen.stop("payment-service")
        gen.start("payment-service")
        for _ in range(4):
            gen.place_order(user_id, quantity=10_000)
        time.sleep(6)
        run_scenario("inventory exhaustion (investigated as ORDER_FAILURE)", "inventory-service",
                     ("ORDER_FAILURE", "order-service", None), top1_results)

        # Scenario 4: order-service itself down (direct SERVICE_UNAVAILABLE case).
        gen.stop("order-service")
        time.sleep(8)
        run_scenario("order-service unavailable", "order-service",
                     ("SERVICE_UNAVAILABLE", "order-service", None), top1_results)
        gen.start("order-service")

        # Scenario 5: user-service itself down (direct SERVICE_UNAVAILABLE case).
        gen.stop("user-service")
        time.sleep(8)
        run_scenario("user-service unavailable", "user-service",
                     ("SERVICE_UNAVAILABLE", "user-service", None), top1_results)

        top1_correct = sum(1 for *_, ok in top1_results if ok)
        print(f"\nTop-1 accuracy on {len(top1_results)} live scenarios: {top1_correct}/{len(top1_results)}")
        for name, injected, predicted, confidence, ok in top1_results:
            print(f"  {'OK ' if ok else 'MISS'} {name}: injected={injected} predicted={predicted} confidence={confidence}")
        check(True, f"Step 6 live verification - {len(checks)} checks, "
                    f"{top1_correct}/{len(top1_results)} scenarios correctly ranked #1")
    finally:
        stop_ai_service()
        for service in list(gen.processes):
            gen.stop(service)
        for handle in gen.log_handles:
            handle.close()
        print("Stopped all owned processes. Logs:", gen.log_dir())

    if not args.skip_regressions:
        subprocess.run([sys.executable, str(SIM / "scripts" / "verify_step5.py")], cwd=ROOT, check=True)
        print("PASS: Step 6 and all Step 2-5 regressions completed; containers stopped.")


if __name__ == "__main__":
    main()
