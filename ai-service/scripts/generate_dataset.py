"""Step 6 dataset generator.

Boots the real four simulators + Event Observer against the real Kafka and
Prometheus containers (already started by the operator, same as Step 5's
verify_step5.py), drives the same controlled-failure mechanisms Steps 2 and 5
already use (payment force-failure, payment latency, inventory exhaustion,
stopping a service), and captures genuine Prometheus + Kafka-event-derived
feature snapshots labeled with the *known injected* root-cause service.

This intentionally does not use the Java backend's incident detector: it
queries Prometheus with the same PromQL PrometheusTelemetry.java uses, and
parses the Event Observer's structured JSON logs the same way
simulated-services/scripts/verify_step5.py does, so the captured evidence
exists independently of the detector's own state machine.

Writes ai-service/data/root_cause_dataset.csv (overwritten each run).

Reproducibility: the *procedure* (which scenarios run, in which order, what
traffic patterns and sleep timings) is fixed and seeded (random.seed(42) for
the parameter jitter below). The *captured values* will still vary run to
run because this is real telemetry from a live system, not resampled from a
fixed distribution - that is the point (see docs/ml-root-cause.md). Only
model training on a saved CSV is bit-for-bit reproducible.
"""
from __future__ import annotations

import csv
import json
import random
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulated-services"
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PORTS = {"user-service": 8082, "order-service": 8083, "payment-service": 8084,
         "inventory-service": 8085, "event-observer": 8086}
WINDOW_SECONDS = 20
RUN_ID = "step6-" + uuid.uuid4().hex[:12]

random.seed(42)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
processes: dict[str, subprocess.Popen] = {}
log_paths: dict[str, list[Path]] = {}
log_handles = []
rows_written = 0


def log_dir() -> Path:
    path = Path.cwd() / ".step6-dataset-logs"
    path.mkdir(exist_ok=True)
    return path


def fetch(url, data=None, expected=None, correlation=None, method=None):
    headers = {"Content-Type": "application/json"}
    if correlation:
        headers["X-Correlation-ID"] = correlation
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        response = opener.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        if expected is not None and response.status != expected:
            print(f"  (traffic call {url} -> {response.status}, expected {expected})")
        return response.status, (json.loads(raw) if raw else None)


def http(service, path, data=None, expected=None, correlation=None):
    return fetch(f"http://127.0.0.1:{PORTS[service]}{path}", data, expected, correlation)


def start(service: str, **overrides):
    path = log_dir() / f"{service}-{len(log_paths.get(service, []))}.log"
    log_paths.setdefault(service, []).append(path)
    handle = path.open("w", encoding="utf-8")
    log_handles.append(handle)
    settings = {"server.port": PORTS[service], "server.address": "0.0.0.0",
                "spring.kafka.bootstrap-servers": "localhost:9092", "events.topic": "incident-events",
                "events.enabled": "true"}
    if service == "inventory-service":
        settings["inventory.initial-stock"] = 100
    if service == "payment-service":
        settings.update({"simulation.force-failure": "false", "simulation.failure-rate": 0, "simulation.latency-ms": 0})
    if service == "event-observer":
        settings.update({"server.address": "127.0.0.1", "spring.kafka.consumer.group-id": RUN_ID + "-observer"})
    settings.update(overrides)
    project = SIM / service
    jar = project / "target" / f"{service}-0.1.0-SNAPSHOT.jar"
    if not jar.exists():
        raise RuntimeError(f"Build {service} first: mvn -f {project}/pom.xml -DskipTests package")
    command = ["java", "-jar", str(jar)] + [f"--{k}={v}" for k, v in settings.items()]
    processes[service] = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        if processes[service].poll() is not None:
            raise RuntimeError(f"{service} exited early; see {path}")
        try:
            status, body = http(service, "/actuator/health")
            if status == 200 and body.get("status") == "UP":
                print(f"  {service} UP")
                return
        except OSError:
            pass
        time.sleep(0.2)
    raise TimeoutError(f"{service} did not become healthy")


def stop(service: str):
    process = processes.pop(service, None)
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def prom_query(expr: str):
    url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    req = urllib.request.Request(url)
    with opener.open(req, timeout=10) as response:
        payload = json.loads(response.read().decode())
    if payload.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {expr}")
    return payload["data"]["result"]


def prom_values(expr: str, label: str = "service") -> dict[str, float]:
    result = {}
    for row in prom_query(expr):
        value = float(row["value"][1])
        result[row["metric"].get(label, "")] = value
    return result


def event_counts(window_seconds: int) -> dict[str, dict[str, int]]:
    """Parses Event Observer's structured JSON logs for EVENT_RECEIVED rows
    within the last window_seconds, grouped by sourceService -> eventType -> count."""
    now = datetime.now(timezone.utc)
    counts: dict[str, dict[str, int]] = {}
    for path in log_paths.get("event-observer", []):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("operation") != "EVENT_RECEIVED":
                continue
            ts_raw = row.get("eventTimestamp")
            if not ts_raw:
                continue
            try:
                ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            if (now - ts).total_seconds() > window_seconds or ts > now:
                continue
            service = row.get("sourceService", "")
            event_type = row.get("eventType", "")
            counts.setdefault(service, {}).setdefault(event_type, 0)
            counts[service][event_type] += 1
    return counts


def snapshot() -> dict:
    window = f"{WINDOW_SECONDS}s"
    scope = '{job="simulated-services"}'
    http_scope = '{job="simulated-services",uri!~"/actuator.*"}'
    up = prom_values(f"up{scope}")
    count = prom_values(f"sum by(service)(increase(http_server_requests_seconds_count{http_scope}[{window}]))")
    errors = prom_values(
        f'sum by(service)(increase(http_server_requests_seconds_count'
        f'{{job="simulated-services",uri!~"/actuator.*",status=~"5.."}}[{window}]))')
    duration = prom_values(f"sum by(service)(increase(http_server_requests_seconds_sum{http_scope}[{window}]))")
    downstream_rows = prom_query(
        f'sum by(service,operation)(increase(simulation_orders_downstream_failures_total{scope}[{window}]))')
    downstream = {"payment-service": 0.0, "inventory-service": 0.0}
    for row in downstream_rows:
        if row["metric"].get("service") != "order-service":
            continue
        operation = row["metric"].get("operation", "")
        dependency = {"PROCESS_PAYMENT": "payment-service", "RESERVE_INVENTORY": "inventory-service",
                      "RELEASE_INVENTORY": "inventory-service"}.get(operation)
        if dependency:
            downstream[dependency] += float(row["value"][1])

    def rate(service: str) -> float:
        requests = count.get(service, 0.0)
        return (errors.get(service, 0.0) / requests) if requests > 0 else 0.0

    def latency(service: str) -> float:
        requests = count.get(service, 0.0)
        return (duration.get(service, 0.0) * 1000 / requests) if requests > 0 else 0.0

    kafka = event_counts(WINDOW_SECONDS)
    payment_failed = kafka.get("payment-service", {}).get("PaymentFailed", 0)
    inventory_failed = kafka.get("inventory-service", {}).get("InventoryReservationFailed", 0)
    order_failed = (kafka.get("order-service", {}).get("OrderRejected", 0)
                     + kafka.get("order-service", {}).get("OrderReviewRequired", 0))

    return {
        "user_available": 1.0 if up.get("user-service") == 1 else 0.0,
        "order_available": 1.0 if up.get("order-service") == 1 else 0.0,
        "payment_available": 1.0 if up.get("payment-service") == 1 else 0.0,
        "inventory_available": 1.0 if up.get("inventory-service") == 1 else 0.0,
        "user_request_count": count.get("user-service", 0.0),
        "user_error_rate": rate("user-service"),
        "user_latency_ms": latency("user-service"),
        "order_request_count": count.get("order-service", 0.0),
        "order_error_rate": rate("order-service"),
        "order_latency_ms": latency("order-service"),
        "payment_request_count": count.get("payment-service", 0.0),
        "payment_error_rate": rate("payment-service"),
        "payment_latency_ms": latency("payment-service"),
        "inventory_request_count": count.get("inventory-service", 0.0),
        "inventory_error_rate": rate("inventory-service"),
        "inventory_latency_ms": latency("inventory-service"),
        "payment_failure_event_count": float(payment_failed),
        "inventory_failure_event_count": float(inventory_failed),
        "order_failure_event_count": float(order_failed),
        "downstream_payment_failure_count": downstream["payment-service"],
        "downstream_inventory_failure_count": downstream["inventory-service"],
    }


def write_rows(writer, root_cause: str, contexts: list[tuple], features: dict):
    global rows_written
    for incident_type, affected_service, downstream_service in contexts:
        row = {"incident_type": incident_type, "affected_service": affected_service,
               "downstream_service": downstream_service or "none", "root_cause_service": root_cause}
        row.update(features)
        writer.writerow(row)
        rows_written += 1


def new_user() -> str:
    _, body = http("user-service", "/api/users",
                    {"name": "Step6", "email": f"step6-{uuid.uuid4().hex[:8]}@example.test"}, correlation=RUN_ID)
    return body["id"]


def place_order(user_id: str, quantity: int = 1, amount: float = 25.0, correlation: str | None = None):
    http("order-service", "/api/orders",
         {"userId": user_id, "productId": "SKU-001", "quantity": quantity, "amount": amount},
         correlation=correlation or f"{RUN_ID}-{uuid.uuid4().hex[:8]}")


def direct_payment(user_id: str, amount: float = 10.0, correlation: str | None = None):
    http("payment-service", "/api/payments",
         {"userId": user_id, "orderId": str(uuid.uuid4()), "amount": amount},
         correlation=correlation or f"{RUN_ID}-{uuid.uuid4().hex[:8]}")


def eventually_targets_up():
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        rows = prom_query('up{job="simulated-services"}')
        if len(rows) == 4 and all(row["value"][1] == "1" for row in rows):
            return
        time.sleep(1)
    raise TimeoutError("Prometheus never scraped all four services")


def run_phase(writer, name: str, root_cause: str, contexts: list[tuple], traffic, snapshots: int, interval: float):
    print(f"Phase: {name} (root cause={root_cause}, {snapshots} snapshots)")
    for i in range(snapshots):
        traffic(i)
        time.sleep(interval)
        features = snapshot()
        write_rows(writer, root_cause, contexts, features)
    print(f"  captured {snapshots * len(contexts)} rows")


def main():
    for service, port in PORTS.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} occupied; stop manually running project services first")
    with socket.create_connection(("localhost", 9092), timeout=5):
        pass
    opener.open("http://127.0.0.1:9090/-/ready", timeout=5).close()

    DATA_DIR.mkdir(exist_ok=True)
    csv_path = DATA_DIR / "root_cause_dataset.csv"
    from app.ml.schema import FEATURE_COLUMNS, TARGET_COLUMN  # local import: needs ai-service/ on sys.path

    try:
        print("Starting simulators and event observer...")
        start("event-observer")
        start("user-service")
        start("inventory-service")
        start("payment-service")
        start("order-service")
        print("Waiting for Prometheus to scrape all four targets...")
        eventually_targets_up()
        print("Settling (clear stale rolling-window samples from earlier runs)...")
        time.sleep(WINDOW_SECONDS + 3)

        user_id = new_user()

        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FEATURE_COLUMNS + [TARGET_COLUMN])
            writer.writeheader()

            # --- payment-service root cause: forced failures ---
            stop("payment-service")
            start("payment-service", **{"simulation.force-failure": "true"})
            run_phase(writer, "payment-force-failure", "payment-service",
                      [("PAYMENT_FAILURE", "payment-service", None), ("ORDER_FAILURE", "order-service", None)],
                      lambda i: [place_order(user_id, quantity=random.randint(1, 3)) for _ in range(2)],
                      snapshots=8, interval=6)

            # --- payment-service root cause: elevated latency (no errors yet) ---
            stop("payment-service")
            start("payment-service", **{"simulation.latency-ms": 900})
            direct_payment(user_id)  # warm the request/duration counters before the measured burst
            run_phase(writer, "payment-latency", "payment-service",
                      [("HIGH_LATENCY", "payment-service", None),
                       ("DOWNSTREAM_FAILURE", "order-service", "payment-service")],
                      lambda i: [direct_payment(user_id), place_order(user_id)],
                      snapshots=8, interval=6)

            # --- payment-service root cause: latency high enough to time out downstream calls ---
            stop("payment-service")
            start("payment-service", **{"simulation.latency-ms": 2200})
            place_order(user_id)  # warm
            run_phase(writer, "payment-timeout", "payment-service",
                      [("HIGH_ERROR_RATE", "order-service", None),
                       ("DOWNSTREAM_FAILURE", "order-service", "payment-service")],
                      lambda i: [place_order(user_id) for _ in range(2)],
                      snapshots=8, interval=6)

            # --- inventory-service root cause: reservation exhaustion ---
            stop("payment-service")
            start("payment-service")
            run_phase(writer, "inventory-exhaustion", "inventory-service",
                      [("INVENTORY_FAILURE", "inventory-service", None), ("ORDER_FAILURE", "order-service", None)],
                      lambda i: [place_order(user_id, quantity=10_000) for _ in range(2)],
                      snapshots=12, interval=6)

            # --- order-service root cause: the service itself is down ---
            stop("order-service")
            time.sleep(8)  # let Prometheus record a few down scrapes before the first snapshot
            run_phase(writer, "order-unavailable", "order-service",
                      [("SERVICE_UNAVAILABLE", "order-service", None)],
                      lambda i: None, snapshots=12, interval=5)
            start("order-service")

            # --- user-service root cause: the service itself is down ---
            stop("user-service")
            time.sleep(8)
            run_phase(writer, "user-unavailable", "user-service",
                      [("SERVICE_UNAVAILABLE", "user-service", None)],
                      lambda i: None, snapshots=12, interval=5)

        print(f"\nWrote {rows_written} rows to {csv_path}")
    finally:
        for service in list(processes):
            stop(service)
        for handle in log_handles:
            handle.close()
        print("Stopped all owned Java processes. Logs:", log_dir())


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
