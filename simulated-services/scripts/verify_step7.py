"""Step 7 live verification: the AI investigation agent against the real
running architecture.

Requires: built JVM jars (four simulators + event-observer + backend), the
Step 6 trained model artifact, and Kafka + Prometheus already running (same
precondition as verify_step5.py/verify_step6.py).

Two ai-service configurations are exercised, both deterministic and free of
any paid LLM call (no LLM_API_KEY is required or used):

1. No LLM_API_KEY configured -> get_llm_provider() returns NullProvider ->
   every investigation automatically uses the deterministic FALLBACK path
   (app/investigation/fallback.py), which is genuinely evidence-grounded: it
   is built directly from the real incident, the real Step 6 ML prediction
   and the real live Prometheus snapshot, not canned text. This is what the
   "must still run without an API key" requirement is checked against, and
   it is the meaningful part of this script - it can actually confirm the
   investigation references real evidence and, when the evidence supports
   it, identifies payment-service as the leading hypothesis.
2. LLM_PROVIDER=fake -> FakeLLMProvider (a fixed canned JSON response, no
   evidence-awareness) - this only smoke-tests that the "llm" code path
   (provider -> response parsing -> generated_by=llm) is wired correctly; it
   is not evidence-grounded and is not used for the correctness checks above.

At the end this re-runs verify_step6.py, which itself chains to
verify_step5/4/3/2 and brings the Compose stack down - so a single
`python verify_step7.py` also confirms Steps 2-6 still work.
Pass --skip-regressions to run Step 7 alone.
"""
import argparse
import json
import os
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
import generate_dataset as gen  # noqa: E402  (reuses start/stop/traffic/Prometheus helpers)

from app.investigation.telemetry import PrometheusClient, metrics_to_ml_features  # noqa: E402

AI_PORT = 8000
BACKEND_PORT = 8081
checks: list[str] = []
ai_process = None
ai_log = None
backend_process = None
backend_log = None


def check(ok: bool, message: str):
    if not ok:
        raise AssertionError(message)
    checks.append(message)
    print("PASS:", message, flush=True)


def fetch(url, data=None, method=None, expected=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method=method)
    try:
        response = gen.opener.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        if expected is not None and response.status != expected:
            raise AssertionError(f"{url}: {response.status} != {expected}: {raw[:300]}")
        return response.status, (json.loads(raw) if raw else None)


def start_backend():
    global backend_process, backend_log
    log_dir = gen.log_dir()
    backend_log = (log_dir / "backend.log").open("w", encoding="utf-8")
    jar = ROOT / "backend" / "target" / "backend-0.1.0-SNAPSHOT.jar"
    if not jar.exists():
        raise RuntimeError(f"Build the backend first: mvn -f {ROOT / 'backend' / 'pom.xml'} -DskipTests package")
    settings = {
        "server.port": BACKEND_PORT, "server.address": "127.0.0.1",
        "spring.kafka.bootstrap-servers": "localhost:9092", "events.topic": "incident-events",
        "spring.kafka.consumer.group-id": gen.RUN_ID + "-backend",
        "incident-detection.enabled": "true", "incident-detection.evaluation-interval-ms": 1000,
        "incident-detection.window-seconds": 20, "incident-detection.minimum-requests": 3,
        "incident-detection.latency-threshold-ms": 600, "incident-detection.unhealthy-duration-ms": 6000,
        "incident-detection.error-rate-threshold": .2, "incident-detection.payment-failure-threshold": 3,
        "incident-detection.inventory-failure-threshold": 3, "incident-detection.order-failure-threshold": 3,
        "incident-detection.downstream-failure-threshold": 3, "incident-detection.telemetry-freshness-ms": 10000,
        "incident-detection.prometheus-url": "http://127.0.0.1:9090",
    }
    command = ["java", "-jar", str(jar)] + [f"--{k}={v}" for k, v in settings.items()]
    backend_process = subprocess.Popen(command, stdout=backend_log, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        if backend_process.poll() is not None:
            raise RuntimeError(f"backend exited early; see {backend_log.name}")
        try:
            status, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/health")
            if status == 200 and body.get("status") == "UP":
                check(True, "backend starts and health is UP")
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise TimeoutError("backend did not become healthy")


def stop_backend():
    global backend_process
    if backend_process is None:
        return
    if backend_process.poll() is None:
        backend_process.terminate()
    try:
        backend_process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        backend_process.kill()
        backend_process.wait(timeout=10)
    backend_process = None
    if backend_log:
        backend_log.close()


def start_ai_service(env_overrides: dict):
    global ai_process, ai_log
    stop_ai_service()
    log_dir = gen.log_dir()
    ai_log = (log_dir / f"ai-service-{env_overrides.get('LLM_PROVIDER','openai')}.log").open("w", encoding="utf-8")
    python = AI / ".venv" / "Scripts" / "python.exe"
    env = dict(os.environ)
    env.pop("LLM_API_KEY", None)  # never inherit a real key into this deterministic verification run
    env["BACKEND_BASE_URL"] = f"http://127.0.0.1:{BACKEND_PORT}"
    env["PROMETHEUS_URL"] = "http://127.0.0.1:9090"
    env.update(env_overrides)
    ai_process = subprocess.Popen(
        [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(AI_PORT)],
        cwd=AI, stdout=ai_log, stderr=subprocess.STDOUT, env=env,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if ai_process.poll() is not None:
            raise RuntimeError("ai-service exited early; see " + str(ai_log.name))
        try:
            status, body = fetch(f"http://127.0.0.1:{AI_PORT}/health")
            if status == 200 and body.get("status") == "UP":
                check(True, f"ai-service starts and health is UP (LLM_PROVIDER={env_overrides.get('LLM_PROVIDER','openai (no key)')})")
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


def incidents():
    _, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents")
    return body


def eventually(predicate, message, timeout=65):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            check(True, message)
            return result
        time.sleep(0.5)
    raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-regressions", action="store_true")
    args = parser.parse_args()

    for service, port in {**gen.PORTS, "backend": BACKEND_PORT, "ai-service": AI_PORT}.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} occupied; stop manually running project services first")
    gen.opener.open("http://127.0.0.1:9090/-/ready", timeout=5).close()
    with socket.create_connection(("localhost", 9092), timeout=5):
        pass

    try:
        print("Starting simulators, event observer, backend and ai-service...")
        gen.start("event-observer")
        gen.start("user-service")
        gen.start("inventory-service")
        gen.start("payment-service")
        gen.start("order-service")
        gen.eventually_targets_up()
        check(True, "Prometheus scrapes all four simulated services")
        start_backend()
        start_ai_service({"LLM_PROVIDER": "openai"})  # no key present -> NullProvider -> deterministic fallback

        print("Settling (clear stale rolling-window samples)...")
        time.sleep(gen.WINDOW_SECONDS + 3)
        user_id = gen.new_user()

        print("\nInjecting a controlled payment-service failure...")
        gen.stop("payment-service")
        gen.start("payment-service", **{"simulation.force-failure": "true"})
        for _ in range(4):
            gen.place_order(user_id)

        incident = eventually(
            lambda: next((i for i in incidents() if i["incidentType"] == "PAYMENT_FAILURE"
                          and i["affectedService"] == "payment-service" and i["status"] == "OPEN"), None),
            "Step 5 detects the PAYMENT_FAILURE incident",
        )
        incident_id = incident["incidentId"]

        # Confirm Step 6 predicts payment-service, independently of Step 7.
        prometheus = PrometheusClient("http://127.0.0.1:9090", 5)
        metrics = prometheus.get_service_metrics(gen.WINDOW_SECONDS)
        features = metrics_to_ml_features(metrics)
        _, ml_body = fetch(f"http://127.0.0.1:{AI_PORT}/api/ml/root-cause/predict", {
            "incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service", "features": features,
        }, expected=200)
        check(ml_body["prediction"]["root_cause"] == "payment-service",
              f"Step 6 predicts payment-service (got {ml_body['prediction']})")

        print("\nSubmitting the incident to Step 7 (no LLM key -> deterministic fallback path)...")
        status, investigation = fetch(f"http://127.0.0.1:{AI_PORT}/api/investigations",
                                       {"incident_id": incident_id}, expected=200)
        check(investigation["incident_id"] == incident_id, "investigation references the submitted incident_id")
        check(investigation["generated_by"] == "fallback",
              "no API key configured correctly triggers the deterministic fallback, not a crash")
        check("DETERMINISTIC FALLBACK" in investigation["investigation_notes"],
              "fallback investigation clearly states it is not LLM-generated")
        check(investigation["likely_root_cause"]["service"] == "payment-service",
              f"investigation identifies payment-service as the leading hypothesis "
              f"(got {investigation['likely_root_cause']})")
        types = {item["type"] for item in investigation["evidence"]}
        check(types.issubset({"observed", "ml_prediction", "inference", "missing"}),
              "every evidence item is tagged as observed/ml_prediction/inference/missing")
        check(any(item["type"] == "observed" and item["signal"] == "PAYMENT_FAILURE"
                  for item in investigation["evidence"]),
              "investigation evidence references the incident's own real recorded signal")
        check(any(item["type"] == "ml_prediction" for item in investigation["evidence"]),
              "investigation evidence includes the Step 6 ML prediction, separated from observed facts")
        check(len(investigation["missing_evidence"]) > 0,
              "investigation explicitly represents missing evidence (Kafka/deployment history limitations)")
        check(len(investigation["recommended_checks"]) > 0, "investigation includes recommended next checks")

        fetched_status, fetched = fetch(f"http://127.0.0.1:{AI_PORT}/api/investigations/{investigation['investigation_id']}", expected=200)
        check(fetched == investigation, "investigation is retrievable by ID")

        status, missing = fetch(f"http://127.0.0.1:{AI_PORT}/api/investigations",
                                 {"incident_id": "00000000-0000-0000-0000-000000000000"}, expected=404)
        check(True, "investigating an unknown incident_id returns 404, not a crash")

        print("\nSwitching to LLM_PROVIDER=fake to smoke-test the LLM code path (no network, no cost)...")
        start_ai_service({"LLM_PROVIDER": "fake"})
        status, fake_investigation = fetch(f"http://127.0.0.1:{AI_PORT}/api/investigations",
                                            {"incident_id": incident_id}, expected=200)
        check(fake_investigation["generated_by"] == "llm", "FakeLLMProvider path returns generated_by=llm")
        check(fake_investigation["provider"] == "fake", "response names the fake provider explicitly")

        gen.stop("payment-service")
        gen.start("payment-service")
        eventually(
            lambda: next((i for i in incidents() if i["incidentId"] == incident_id), {}).get("status") == "RESOLVED",
            "the underlying Step 5 incident resolves after recovery (Step 5 unaffected by Step 7)",
        )

        print(f"\nPASS: Step 7 live verification - {len(checks)} checks.")
    finally:
        stop_ai_service()
        stop_backend()
        for service in list(gen.processes):
            gen.stop(service)
        for handle in gen.log_handles:
            handle.close()
        print("Stopped all owned processes. Logs:", gen.log_dir())

    if not args.skip_regressions:
        subprocess.run([sys.executable, str(SIM / "scripts" / "verify_step6.py")], cwd=ROOT, check=True)
        print("PASS: Step 7 and all Step 2-6 regressions completed; containers stopped.")


if __name__ == "__main__":
    main()
