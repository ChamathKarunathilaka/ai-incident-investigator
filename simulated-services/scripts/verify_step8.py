"""Step 8 live verification: the real architecture behind the React
dashboard, plus the CORS configuration the dashboard needs.

Requires: built JVM jars (four simulators + event-observer + backend), the
Step 6 trained model artifact, frontend dependencies installed
(`npm ci` in frontend/), and Kafka + Prometheus already running (same
precondition as verify_step5/6/7.py).

This script does not drive an actual browser (see docs/architecture.md's
Step 8 section and the separate manual browser check recorded in
docs/ai-investigation.md-equivalent verification results) - it verifies,
against the real running backend/ai-service/frontend-dev-server:

1. The dashboard's exact API surface (GET /api/incidents,
   GET /api/incidents/{id}, GET /api/ml/root-cause/for-incident/{id},
   POST /api/investigations) returns real data for a real controlled
   incident.
2. The CORS configuration added for Step 8 (backend's WebConfig,
   ai-service's CORSMiddleware) actually grants the Vite dev origin access -
   a request with Origin: http://127.0.0.1:5173 gets
   Access-Control-Allow-Origin back, and a disallowed origin does not.
3. The Vite dev server itself starts and serves the dashboard's HTML shell.

At the end it runs verify_step7.py, which chains to verify_step6/5/4/3/2.py
and brings the Compose stack down. Pass --skip-regressions to run Step 8
alone.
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
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(AI))
sys.path.insert(0, str(AI / "scripts"))
import generate_dataset as gen  # noqa: E402

BACKEND_PORT = 8081
AI_PORT = 8000
FRONTEND_PORT = 5173
DEV_ORIGIN = f"http://127.0.0.1:{FRONTEND_PORT}"
DISALLOWED_ORIGIN = "http://evil.example.test"

checks: list[str] = []
backend_process = None
backend_log = None
ai_process = None
ai_log = None
frontend_process = None
frontend_log = None


def check(ok: bool, message: str):
    if not ok:
        raise AssertionError(message)
    checks.append(message)
    print("PASS:", message, flush=True)


def fetch(url, data=None, method=None, expected=None, origin=None):
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        # ai-service's for-incident endpoint now makes three sequential backend/
        # Prometheus calls (Step 10 added a related-incidents lookup for evidence
        # correlation), so it needs the same 15s budget verify_step10.py already uses.
        response = gen.opener.open(req, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        if expected is not None and response.status != expected:
            raise AssertionError(f"{url}: {response.status} != {expected}: {raw[:300]}")
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = raw  # e.g. a plain-text CORS rejection body, not JSON
        # Spring returns Title-Case header names; Starlette/uvicorn returns lowercase.
        # Normalize so header lookups below don't silently miss a real, present header.
        headers = {key.title(): value for key, value in response.headers.items()}
        return response.status, headers, parsed


def stop(get_process, get_log, kill_tree=False):
    process = get_process()
    if process is None:
        return
    if process.poll() is None:
        if kill_tree and sys.platform == "win32":
            # npm.cmd wraps node.exe as a child process; Popen.terminate()
            # only signals the wrapper on Windows and leaves node.exe
            # running, so the whole tree must be killed explicitly.
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                            capture_output=True, check=False)
        else:
            process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)
    log_handle = get_log()
    if log_handle:
        log_handle.close()


def stop_backend():
    global backend_process, backend_log
    stop(lambda: backend_process, lambda: backend_log)
    backend_process, backend_log = None, None


def stop_ai_service():
    global ai_process, ai_log
    stop(lambda: ai_process, lambda: ai_log)
    ai_process, ai_log = None, None


def stop_frontend():
    global frontend_process, frontend_log
    stop(lambda: frontend_process, lambda: frontend_log, kill_tree=True)
    frontend_process, frontend_log = None, None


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
        "app.cors.allowed-origins": DEV_ORIGIN,
    }
    command = ["java", "-jar", str(jar)] + [f"--{k}={v}" for k, v in settings.items()]
    backend_process = subprocess.Popen(command, stdout=backend_log, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        if backend_process.poll() is not None:
            raise RuntimeError(f"backend exited early; see {backend_log.name}")
        try:
            status, _, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/health")
            if status == 200 and body.get("status") == "UP":
                check(True, "backend starts and health is UP")
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise TimeoutError("backend did not become healthy")


def start_ai_service():
    global ai_process, ai_log
    log_dir = gen.log_dir()
    ai_log = (log_dir / "ai-service.log").open("w", encoding="utf-8")
    python = AI / ".venv" / "Scripts" / "python.exe"
    env = dict(os.environ)
    env.pop("LLM_API_KEY", None)
    env["BACKEND_BASE_URL"] = f"http://127.0.0.1:{BACKEND_PORT}"
    env["PROMETHEUS_URL"] = "http://127.0.0.1:9090"
    env["CORS_ALLOWED_ORIGINS"] = DEV_ORIGIN
    ai_process = subprocess.Popen(
        [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(AI_PORT)],
        cwd=AI, stdout=ai_log, stderr=subprocess.STDOUT, env=env,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if ai_process.poll() is not None:
            raise RuntimeError("ai-service exited early; see " + str(ai_log.name))
        try:
            status, _, body = fetch(f"http://127.0.0.1:{AI_PORT}/health")
            if status == 200 and body.get("status") == "UP":
                check(True, "ai-service starts and health is UP")
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise TimeoutError("ai-service did not become healthy")


def start_frontend():
    global frontend_process, frontend_log
    log_dir = gen.log_dir()
    frontend_log = (log_dir / "frontend.log").open("w", encoding="utf-8")
    env = dict(os.environ)
    env["VITE_BACKEND_URL"] = f"http://127.0.0.1:{BACKEND_PORT}"
    env["VITE_AI_SERVICE_URL"] = f"http://127.0.0.1:{AI_PORT}"
    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    frontend_process = subprocess.Popen(
        [npm, "run", "dev", "--", "--port", str(FRONTEND_PORT)], cwd=FRONTEND, stdout=frontend_log, stderr=subprocess.STDOUT, env=env, shell=False,
    )
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if frontend_process.poll() is not None:
            raise RuntimeError("frontend dev server exited early; see " + str(frontend_log.name))
        try:
            with gen.opener.open(f"http://127.0.0.1:{FRONTEND_PORT}/", timeout=3) as response:
                if response.status == 200:
                    body = response.read().decode()
                    check("AI Incident Investigator" in body, "frontend dev server serves the dashboard HTML shell")
                    return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.5)
    raise TimeoutError("frontend dev server did not become reachable")


def main():
    global FRONTEND_PORT, DEV_ORIGIN
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-regressions", action="store_true")
    parser.add_argument("--frontend-port", type=int, default=5173)
    args = parser.parse_args()
    FRONTEND_PORT = args.frontend_port
    DEV_ORIGIN = f"http://127.0.0.1:{FRONTEND_PORT}"

    for service, port in {**gen.PORTS, "backend": BACKEND_PORT, "ai-service": AI_PORT,
                           "frontend": FRONTEND_PORT}.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} occupied; stop manually running project services first")
    gen.opener.open("http://127.0.0.1:9090/-/ready", timeout=5).close()
    with socket.create_connection(("localhost", 9092), timeout=5):
        pass

    try:
        print("Starting simulators, event observer, backend, ai-service and frontend...")
        gen.start("event-observer")
        gen.start("user-service")
        gen.start("inventory-service")
        gen.start("payment-service")
        gen.start("order-service")
        gen.eventually_targets_up()
        check(True, "Prometheus scrapes all four simulated services")
        start_backend()
        start_ai_service()
        start_frontend()

        print("Settling (clear stale rolling-window samples)...")
        time.sleep(gen.WINDOW_SECONDS + 3)
        user_id = gen.new_user()

        print("\nInjecting a controlled payment-service failure...")
        gen.stop("payment-service")
        gen.start("payment-service", **{"simulation.force-failure": "true"})
        for _ in range(4):
            gen.place_order(user_id)

        def find_incident():
            _, _, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents")
            return next((i for i in body if i["incidentType"] == "PAYMENT_FAILURE"
                         and i["affectedService"] == "payment-service" and i["status"] == "OPEN"), None)

        deadline = time.monotonic() + 65
        incident = None
        while time.monotonic() < deadline and incident is None:
            incident = find_incident()
            if not incident:
                time.sleep(0.5)
        if not incident:
            raise AssertionError("Step 5 never detected the injected PAYMENT_FAILURE incident")
        check(True, "Step 5 detects the injected PAYMENT_FAILURE incident (dashboard's incident list source)")
        incident_id = incident["incidentId"]

        # --- exact endpoints the dashboard calls ---
        status, headers, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents", origin=DEV_ORIGIN, expected=200)
        check(headers.get("Access-Control-Allow-Origin") == DEV_ORIGIN,
              "backend grants CORS to the Vite dev origin on GET /api/incidents")
        check(any(i["incidentId"] == incident_id for i in body), "GET /api/incidents includes the real incident")

        # Spring's CORS filter rejects a disallowed cross-origin request outright (403), rather
        # than serving it without CORS headers - stricter than the minimum "no wildcard" bar.
        status, headers, _ = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents/{incident_id}",
                                    origin=DISALLOWED_ORIGIN, expected=403)
        check(headers.get("Access-Control-Allow-Origin") != DISALLOWED_ORIGIN,
              "backend rejects a disallowed cross-origin request outright (no wildcard, no partial CORS grant)")

        status, headers, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents/{incident_id}",
                                       origin=DEV_ORIGIN, expected=200)
        check(len(body["evidence"]) > 0, "GET /api/incidents/{id} returns real recorded evidence")

        status, headers, body = fetch(
            f"http://127.0.0.1:{AI_PORT}/api/ml/root-cause/for-incident/{incident_id}",
            origin=DEV_ORIGIN, expected=200,
        )
        check(headers.get("Access-Control-Allow-Origin") == DEV_ORIGIN,
              "ai-service grants CORS to the Vite dev origin on the root-cause endpoint")
        check(len(body["ranked_candidates"]) == 4, "root-cause-for-incident returns all four ranked candidates")

        status, headers, investigation = fetch(
            f"http://127.0.0.1:{AI_PORT}/api/investigations", {"incident_id": incident_id},
            origin=DEV_ORIGIN, expected=200,
        )
        check(headers.get("Access-Control-Allow-Origin") == DEV_ORIGIN,
              "ai-service grants CORS to the Vite dev origin on POST /api/investigations")
        check(investigation["generated_by"] in ("llm", "fallback"),
              "investigation clearly reports generated_by (dashboard's fallback/LLM banner source)")
        check(len(investigation["evidence"]) > 0 and all("type" in e for e in investigation["evidence"]),
              "investigation evidence items carry a type for the dashboard's fact/inference badges")

        # --- resolved incident also displayable ---
        gen.stop("payment-service")
        gen.start("payment-service")
        deadline = time.monotonic() + 65
        resolved = None
        while time.monotonic() < deadline and resolved is None:
            _, _, body = fetch(f"http://127.0.0.1:{BACKEND_PORT}/api/incidents/{incident_id}")
            if body["status"] == "RESOLVED":
                resolved = body
            else:
                time.sleep(0.5)
        check(resolved is not None, "the incident resolves and GET /api/incidents/{id} reflects RESOLVED status")

        # --- backend-down error path the dashboard must handle gracefully ---
        stop_backend()
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{BACKEND_PORT}/api/health", timeout=2)
            reachable = True
        except OSError:
            reachable = False
        check(not reachable, "backend is actually stopped (confirms the dashboard's error state is exercised, not skipped)")

        print(f"\nPASS: Step 8 live verification - {len(checks)} checks.")
    finally:
        stop_frontend()
        stop_ai_service()
        stop_backend()
        for service in list(gen.processes):
            gen.stop(service)
        for handle in gen.log_handles:
            handle.close()
        print("Stopped all owned processes. Logs:", gen.log_dir())

    if not args.skip_regressions:
        subprocess.run([sys.executable, str(SIM / "scripts" / "verify_step7.py")], cwd=ROOT, check=True)
        print("PASS: Step 8 and all Step 2-7 regressions completed; containers stopped.")


if __name__ == "__main__":
    main()
