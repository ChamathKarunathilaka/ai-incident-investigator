"""Step 9 live verification: the fully containerized stack.

Builds and starts the Compose "full-stack" profile (Kafka, Prometheus, and
all eight application containers - see simulated-services/docker-compose.yml)
and verifies it with real HTTP/API checks against the same host-published
ports the rest of this project's verify_stepN.py scripts already use for
their host-process versions of these services.

This is why this script cannot run at the same time as any
verify_step2..8.py: both bind the identical host ports (8081-8086, 8000,
5173), just backed by a container instead of a `java -jar`/uvicorn process.
See docs/step-9-verification.md for how the two are sequenced instead
(this script tears the container stack down before any host-process
verification runs).

Requires: Docker Desktop / a working `docker compose`, and nothing else
already listening on the ports above.
"""
import argparse
import atexit
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulated-services"
AI = ROOT / "ai-service"
sys.path.insert(0, str(AI))
sys.path.insert(0, str(AI / "scripts"))
import generate_dataset as gen  # noqa: E402  (reuses PORTS, new_user, place_order, opener)

PORTS = {**gen.PORTS, "backend": 8081, "ai-service": 8000, "frontend": 5173}
DEV_ORIGIN = "http://127.0.0.1:5173"
CONTAINER_SERVICES = ["kafka", "prometheus", "user-service", "order-service", "payment-service",
                       "inventory-service", "event-observer", "backend", "ai-service", "frontend"]
checks: list[str] = []
compose_override = None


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
        response = gen.opener.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        if expected is not None and response.status != expected:
            raise AssertionError(f"{url}: {response.status} != {expected}: {raw[:300]}")
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = raw
        # Spring returns Title-Case header names; Starlette/uvicorn returns lowercase.
        headers_out = {key.title(): value for key, value in response.headers.items()}
        return response.status, headers_out, parsed


def compose(*args, env=None, check_call=True, capture=True):
    cmd = ["docker", "compose", "-f", str(SIM / "docker-compose.yml")]
    if compose_override:
        cmd += ["-f", str(compose_override)]
    cmd += list(args)
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    result = subprocess.run(cmd, cwd=SIM, capture_output=capture, text=True, env=full_env)
    if check_call and result.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} failed (exit {result.returncode}):\n"
                            f"{result.stdout}\n{result.stderr}")
    return result


def container_statuses() -> dict:
    # --profile is a global flag and must precede the subcommand, unlike
    # most other options - `docker compose ps --profile X` is rejected.
    result = compose("--profile", "full-stack", "ps", "--format", "json", check_call=False)
    statuses = {}
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        statuses[row["Service"]] = row
    return statuses


def wait_all_healthy(services: list[str], timeout: int = 300):
    deadline = time.monotonic() + timeout
    last = {}
    while time.monotonic() < deadline:
        last = container_statuses()
        def ok(service):
            row = last.get(service)
            if not row:
                return False
            health = row.get("Health", "")
            return health == "healthy" or (health == "" and row.get("State") == "running")
        if all(ok(service) for service in services):
            return
        time.sleep(2)
    raise AssertionError(f"Containers never became healthy within {timeout}s: "
                          f"{ {s: last.get(s, {}).get('Health') or last.get(s, {}).get('State') for s in services} }")


def wait_for(predicate, message, timeout=65, interval=0.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            check(True, message)
            return result
        time.sleep(interval)
    raise AssertionError(message)


def logs_of(service: str) -> str:
    result = compose("logs", "--no-log-prefix", service, check_call=False)
    return result.stdout


def event_observer_received(kind: str) -> bool:
    """Parses each log line as JSON (never a raw substring match - the
    structured JSON encoder's exact whitespace is an implementation detail,
    same reasoning as generate_dataset.py's event_counts())."""
    for line in logs_of("event-observer").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("operation") == "EVENT_RECEIVED" and row.get("eventType") == kind:
            return True
    return False


def main():
    global DEV_ORIGIN, compose_override
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-teardown", action="store_true",
                         help="leave the full-stack profile running after verification (for manual inspection)")
    parser.add_argument("--frontend-port", type=int, default=5173)
    args = parser.parse_args()
    PORTS["frontend"] = args.frontend_port
    DEV_ORIGIN = f"http://127.0.0.1:{args.frontend_port}"
    if args.frontend_port != 5173:
        temporary = tempfile.TemporaryDirectory(prefix="step9-compose-")
        atexit.register(temporary.cleanup)
        compose_override = Path(temporary.name) / "ports.yml"
        compose_override.write_text(
            "services:\n"
            "  frontend:\n"
            f"    ports: !override [\"127.0.0.1:{args.frontend_port}:80\"]\n"
            "  backend:\n"
            f"    environment:\n      CORS_ALLOWED_ORIGINS: {DEV_ORIGIN}\n"
            "  ai-service:\n"
            f"    environment:\n      CORS_ALLOWED_ORIGINS: {DEV_ORIGIN}\n",
            encoding="utf-8",
        )

    for name, port in PORTS.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} ({name}) already occupied; stop other running "
                                    f"services/verify_stepN.py first")

    compose("--profile", "full-stack", "config", "--quiet")
    check(True, "docker compose config is valid for the full-stack profile")

    try:
        print("Building and starting the full-stack profile "
              "(first run builds 8 images; can take several minutes)...")
        compose("--profile", "full-stack", "up", "-d", "--build")
        check(True, "docker compose --profile full-stack up --build succeeded")

        wait_all_healthy(CONTAINER_SERVICES)
        check(True, "all ten containers (Kafka, Prometheus, 8 app services) report healthy")

        # --- individual health/reachability checks (Part 4) ---
        status, _, body = fetch(f"http://127.0.0.1:{PORTS['backend']}/api/health", expected=200)
        check(body.get("status") == "UP", "backend health endpoint responds UP")

        status, _, body = fetch(f"http://127.0.0.1:{PORTS['ai-service']}/health", expected=200)
        check(body.get("status") == "UP", "ai-service health endpoint responds UP")

        for service in ("user-service", "order-service", "payment-service", "inventory-service", "event-observer"):
            status, _, body = fetch(f"http://127.0.0.1:{PORTS[service]}/actuator/health", expected=200)
            check(body.get("status") == "UP", f"{service} actuator health responds UP")

        status, _, body = fetch(f"http://127.0.0.1:{PORTS['frontend']}/", expected=200)
        check("AI Incident Investigator" in body, "frontend container serves the dashboard HTML")

        status, _, _ = fetch("http://127.0.0.1:9090/-/ready", expected=200)
        check(True, "Prometheus is reachable and ready")

        with socket.create_connection(("localhost", 9092), timeout=5):
            pass
        check(True, "Kafka is reachable on its host-published port")

        # --- microservice-to-microservice communication over the Docker network (Part 3/8) ---
        user_id = gen.new_user()
        gen.place_order(user_id)  # default: quantity=1, amount=25 -> reserve, pay, complete
        check(True, "order-service successfully calls inventory-service and payment-service "
                    "by Docker service name (not localhost) and completes an order")

        # --- Prometheus scrapes the containerized simulators (Part 5/8) ---
        def containerized_targets_up():
            _, _, body = fetch("http://127.0.0.1:9090/api/v1/query?query="
                                + urllib.parse.quote('up{job="simulated-services-docker"}'))
            return len(body["data"]["result"]) == 4 and all(r["value"][1] == "1" for r in body["data"]["result"])

        wait_for(containerized_targets_up,
                 "Prometheus scrapes all four containerized simulators via Docker service names "
                 "(job=simulated-services-docker)", timeout=40)

        # --- Kafka event flow reaches the containerized Event Observer (Part 8/11) ---
        check(event_observer_received("OrderCompleted"),
              "containerized event-observer received the real OrderCompleted Kafka event over the Docker network")

        # --- end-to-end incident scenario (Part 8): force payment failure -> ... -> dashboard APIs ---
        print("\nForcing a controlled payment-service failure inside its container...")
        compose("--profile", "full-stack", "up", "-d", "--no-deps", "payment-service",
                env={"SIMULATED_FORCE_FAILURE": "true"})
        wait_all_healthy(["payment-service"], timeout=60)
        for _ in range(4):
            gen.place_order(user_id)

        def find_open_payment_failure():
            _, _, incidents = fetch(f"http://127.0.0.1:{PORTS['backend']}/api/incidents")
            return next((i for i in incidents if i["incidentType"] == "PAYMENT_FAILURE"
                         and i["affectedService"] == "payment-service" and i["status"] == "OPEN"), None)

        incident = wait_for(find_open_payment_failure,
                             "backend's incident detection engine detects the PAYMENT_FAILURE incident "
                             "from the containerized Kafka events", timeout=65)
        incident_id = incident["incidentId"]

        status, _, prediction = fetch(
            f"http://127.0.0.1:{PORTS['ai-service']}/api/ml/root-cause/for-incident/{incident_id}", expected=200)
        check(prediction["prediction"]["root_cause"] == "payment-service",
              f"ML root-cause prediction (Step 6) correctly identifies payment-service "
              f"(got {prediction['prediction']})")

        status, headers, investigation = fetch(
            f"http://127.0.0.1:{PORTS['ai-service']}/api/investigations", {"incident_id": incident_id},
            origin=DEV_ORIGIN, expected=200)
        check(investigation["generated_by"] in ("llm", "fallback"), "AI investigation agent (Step 7) produces "
              "a structured investigation for the containerized incident")
        check(headers.get("Access-Control-Allow-Origin") == DEV_ORIGIN,
              "ai-service grants CORS to the dashboard's origin for the containerized stack too")

        status, headers, _ = fetch(f"http://127.0.0.1:{PORTS['backend']}/api/incidents/{incident_id}",
                                    origin=DEV_ORIGIN, expected=200)
        check(headers.get("Access-Control-Allow-Origin") == DEV_ORIGIN,
              "backend grants CORS to the dashboard's origin for the containerized stack too "
              "(dashboard APIs work end-to-end against Docker)")

        print("Restoring payment-service to normal and confirming recovery...")
        compose("--profile", "full-stack", "up", "-d", "--no-deps", "payment-service",
                env={"SIMULATED_FORCE_FAILURE": "false"})
        wait_all_healthy(["payment-service"], timeout=60)

        def is_resolved():
            _, _, body = fetch(f"http://127.0.0.1:{PORTS['backend']}/api/incidents/{incident_id}")
            return body["status"] == "RESOLVED"

        wait_for(is_resolved, "the containerized incident resolves after payment-service recovers", timeout=65)

        print(f"\nPASS: Step 9 live verification - {len(checks)} checks.")
    finally:
        if args.skip_teardown:
            print("--skip-teardown set: leaving the full-stack profile running.")
        else:
            print("\nTearing down the full-stack profile...")
            compose("--profile", "full-stack", "down", check_call=False)
            print("Stopped and removed the full-stack containers.")


if __name__ == "__main__":
    main()
