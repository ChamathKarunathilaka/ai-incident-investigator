"""Step 4 live verification: real HTTP metrics, Prometheus scrapes and Kafka receipts.

Build the five Java projects and run docker compose --profile monitoring up -d
from simulated-services first. This script owns only its Java processes and
stops them on exit. It requires the documented default ports.
"""
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    ports = {"user-service": 8082, "order-service": 8083, "payment-service": 8084,
             "inventory-service": 8085, "event-observer": 8086}
    services = set(ports) - {"event-observer"}
    run_id = "step4-" + uuid.uuid4().hex
    log_dir = Path(tempfile.mkdtemp(prefix="ai-investigator-step4-"))
    processes, handles, paths, checks = {}, [], {}, []
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def check(condition, message):
        if not condition:
            raise AssertionError(message)
        checks.append(message)
        print("PASS:", message, flush=True)

    def fetch(url, data=None, expected=200, correlation=None):
        headers = {"Content-Type": "application/json"}
        if correlation:
            headers["X-Correlation-ID"] = correlation
        req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(), headers=headers)
        try:
            response = opener.open(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read().decode()
            if response.status != expected:
                raise AssertionError(f"{url}: expected {expected}, got {response.status}: {body}")
            if correlation and response.headers.get("X-Correlation-ID") != correlation:
                raise AssertionError(f"Correlation header changed: {url}")
            return body

    def http(service, path, data=None, expected=200, correlation=run_id):
        return json.loads(fetch(f"http://127.0.0.1:{ports[service]}{path}", data, expected,
                                correlation if service != "event-observer" else None))

    def scrape(service):
        return fetch(f"http://127.0.0.1:{ports[service]}/actuator/prometheus", correlation=run_id)

    def samples(text):
        for line in text.splitlines():
            match = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*?)\})?\s+(\S+)', line)
            if match:
                labels = {key: json.loads('"' + value + '"')
                          for key, value in re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', match.group(2) or "")}
                yield match.group(1), labels, float(match.group(3))

    def metric(service, name, **labels):
        found = [value for key, tags, value in samples(scrape(service))
                 if key == name and all(tags.get(k) == v for k, v in labels.items())]
        if not found:
            raise AssertionError(f"Missing {name}{labels} in {service}")
        return sum(found)

    def query(expression):
        url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": expression})
        body = json.loads(fetch(url))
        if body.get("status") != "success":
            raise AssertionError(body)
        return body["data"]["result"]

    def wait_scrapes(after):
        deadline = time.monotonic() + 40
        targets = []
        while time.monotonic() < deadline:
            body = json.loads(fetch("http://127.0.0.1:9090/api/v1/targets"))
            targets = [target for target in body["data"]["activeTargets"]
                       if target["labels"].get("job") == "simulated-services"]
            if (len(targets) == 4 and {t["labels"]["service"] for t in targets} == services
                    and all(t["health"] == "up" and datetime.fromisoformat(
                        t["lastScrape"].replace("Z", "+00:00")).timestamp() >= after for t in targets)):
                return targets
            time.sleep(0.5)
        raise AssertionError(f"Prometheus could not freshly scrape all services: {targets}")

    def rows(service):
        result = []
        for path in paths.get(service, []):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    result.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return result

    def wait_events(correlation, expected):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            received = [row for row in rows("event-observer") if row.get("operation") == "EVENT_RECEIVED"
                        and row.get("correlationId") == correlation]
            if Counter(row["eventType"] for row in received) == Counter(expected):
                return received
            time.sleep(0.2)
        raise AssertionError(f"Kafka events not received for {correlation}: {received}")

    def stop(service):
        process = processes.pop(service, None)
        if process:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

    def start(service, **overrides):
        path = log_dir / f"{service}-{len(handles)}.log"
        paths.setdefault(service, []).append(path)
        handle = path.open("w", encoding="utf-8")
        handles.append(handle)
        # Docker must reach host services. Ordinary development still defaults to loopback.
        settings = {"server.address": "0.0.0.0", "server.port": ports[service],
                    "logging.level.root": "INFO", "logging.level.org.springframework": "INFO",
                    "events.enabled": "true", "events.topic": "incident-events",
                    "spring.kafka.bootstrap-servers": "localhost:9092"}
        if service == "payment-service":
            settings.update({"simulation.force-failure": "false", "simulation.failure-rate": "0",
                             "simulation.latency-ms": "0"})
        if service == "inventory-service":
            settings["inventory.initial-stock"] = 10
        if service == "order-service":
            settings.update({"downstream.inventory-url": "http://127.0.0.1:8085",
                             "downstream.payment-url": "http://127.0.0.1:8084",
                             "downstream.connect-timeout-ms": 500, "downstream.read-timeout-ms": 1000})
        if service == "event-observer":
            settings.update({"server.address": "127.0.0.1", "spring.kafka.consumer.group-id": run_id})
        settings.update(overrides)
        command = ["java", "-jar", str(root / service / "target" / f"{service}-0.1.0-SNAPSHOT.jar")]
        command += [f"--{key}={value}" for key, value in settings.items()]
        processes[service] = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if processes[service].poll() is not None:
                raise RuntimeError(f"{service} exited; see {path}")
            try:
                if http(service, "/actuator/health").get("status") == "UP":
                    check(True, f"{service} starts and health is UP")
                    return
            except OSError:
                pass
            time.sleep(0.2)
        raise TimeoutError(f"{service} startup timed out")

    try:
        for service, port in ports.items():
            if not (root / service / "target" / f"{service}-0.1.0-SNAPSHOT.jar").is_file():
                raise RuntimeError(f"Build {service} first")
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError(f"Port {port} occupied; stop manually running services")
        fetch("http://127.0.0.1:9090/-/ready")
        with socket.create_connection(("localhost", 9092), timeout=5):
            pass
        check(True, "Prometheus is ready and Kafka is reachable")
        for service in ("event-observer", "user-service", "inventory-service", "payment-service", "order-service"):
            start(service)
        for service in sorted(services):
            body = scrape(service)
            check("# HELP" in body and "jvm_memory_used_bytes" in body and "process_uptime_seconds" in body,
                  f"{service} exposes Prometheus-format JVM and process metrics")
            check(all(tags.get("service") == service for name, tags, value in samples(body)
                      if name.startswith("simulation_")), f"{service} has fixed service metric labels")
        targets = wait_scrapes(time.time())
        check(all("host.docker.internal:" in t["scrapeUrl"] for t in targets),
              "Prometheus scrapes host Java services through Docker networking")
        up = query('up{job="simulated-services"}')
        check(len(up) == 4 and all(float(sample["value"][1]) == 1 for sample in up),
              "Prometheus reports all four scrape targets up")

        user = http("user-service", "/api/users", {"name": "Telemetry", "email": "telemetry@example.test"}, 201)
        http("user-service", "/api/users", {}, 400)
        http("user-service", "/api/users/" + str(uuid.uuid4()), expected=404)
        check(metric("user-service", "simulation_users_creations_total") == 1,
              "user creation increments only for valid creation")
        check(metric("user-service", "simulation_users_requests_total", method="POST") == 2,
              "user request count includes invalid HTTP requests")
        check(metric("user-service", "http_server_requests_seconds_count", method="POST", status="400") == 1,
              "standard HTTP status metrics count validation errors")
        order_body = {"userId": user["id"], "productId": "SKU-001", "quantity": 2, "amount": 25.00}
        success = http("order-service", "/api/orders", order_body, 201, run_id + "-success")
        check(success["status"] == "COMPLETED"
              and metric("order-service", "simulation_orders_creations_total") == 1
              and metric("order-service", "simulation_orders_outcomes_total", outcome="completed") == 1,
              "successful order increments created and completed metrics")
        check(metric("payment-service", "simulation_payments_attempts_total") == 1
              and metric("payment-service", "simulation_payments_outcomes_total", outcome="succeeded") == 1,
              "successful payment increments attempt and success metrics")
        check(metric("inventory-service", "simulation_inventory_reservation_attempts_total") == 1
              and metric("inventory-service", "simulation_inventory_reservation_successes_total") == 1,
              "successful reservation increments inventory metrics")
        check(metric("order-service", "simulation_orders_processing_seconds_count", outcome="completed") == 1
              and metric("order-service", "simulation_orders_processing_seconds_sum", outcome="completed") > 0,
              "order processing duration is recorded")
        wait_events(run_id + "-success", ["OrderCreated", "InventoryReserved", "PaymentProcessed", "OrderCompleted"])
        check(True, "Kafka observer still receives success events with the same correlation ID")

        http("order-service", "/api/orders", {**order_body, "quantity": 100}, 409, run_id + "-inventory-failure")
        check(metric("inventory-service", "simulation_inventory_reservation_failures_total",
                     reason="INSUFFICIENT_INVENTORY") == 1,
              "inventory exhaustion increments its failure reason")
        check(metric("order-service", "simulation_orders_downstream_failures_total",
                     operation="RESERVE_INVENTORY", reason="REJECTED") == 1,
              "order counts rejected downstream inventory calls")
        stop("payment-service")
        start("payment-service", **{"simulation.force-failure": "true"})
        failed = http("order-service", "/api/orders", order_body, 422, run_id + "-payment-failure")
        check(failed["inventoryStatus"] == "RELEASED"
              and metric("payment-service", "simulation_payments_outcomes_total", outcome="failed") == 1,
              "forced payment failure increments failure metric and preserves rollback")
        check(metric("order-service", "simulation_orders_outcomes_total", outcome="rejected") == 2
              and metric("order-service", "simulation_orders_downstream_failures_total",
                         operation="PROCESS_PAYMENT", reason="REJECTED") == 1,
              "rejected orders and downstream payment failures are counted")
        http("inventory-service", "/api/inventory/SKU-001/release", {"reservationId": failed["id"]})
        check(metric("inventory-service", "simulation_inventory_releases_total") == 1,
              "repeated release does not inflate rollback count")
        wait_events(run_id + "-payment-failure", [
            "OrderCreated", "InventoryReserved", "PaymentFailed", "InventoryReleased", "OrderRejected"])
        wait_events(run_id + "-inventory-failure", ["OrderCreated", "InventoryReservationFailed", "OrderRejected"])
        check(True, "Kafka failure and compensation events retain correlation IDs")
        wait_scrapes(time.time())
        for expression, expected in [
            ('sum(simulation_orders_outcomes_total{service="order-service",outcome="rejected"})', 2),
            ('sum(simulation_payments_outcomes_total{service="payment-service",outcome="failed"})', 1),
            ('sum(simulation_inventory_releases_total{service="inventory-service"})', 1),
            ('sum(http_server_requests_seconds_count{service="user-service",status="400"})', 1),
        ]:
            result = query(expression)
            check(len(result) == 1 and float(result[0]["value"][1]) == expected,
                  "fresh Prometheus query matches service metric: " + expression)

        stop("payment-service")
        start("payment-service", **{"simulation.latency-ms": "250"})
        http("payment-service", "/api/payments",
             {"orderId": str(uuid.uuid4()), "userId": user["id"], "amount": 10.00}, 201, run_id + "-latency")
        check(metric("payment-service", "simulation_payments_processing_seconds_sum", outcome="succeeded") >= 0.23,
              "payment business timer includes configured artificial latency")
        check(metric("payment-service", "http_server_requests_seconds_sum", method="POST", status="201") >= 0.23,
              "HTTP latency also captures the delayed payment response")
        stop("payment-service")
        start("payment-service", **{"simulation.latency-ms": "2000"})
        uncertain = http("order-service", "/api/orders", order_body, 504, run_id + "-timeout")
        check(uncertain["status"] == "REVIEW_REQUIRED"
              and metric("order-service", "simulation_orders_outcomes_total", outcome="review_required") == 1
              and metric("order-service", "simulation_orders_downstream_failures_total",
                         operation="PROCESS_PAYMENT", reason="TIMEOUT") == 1,
              "payment timeout has distinct review-required and downstream-timeout metrics")
        check(metric("order-service", "http_server_requests_seconds_count", status="504") == 1,
              "HTTP server error count includes downstream timeout response")
        wait_events(run_id + "-timeout",
                    ["OrderCreated", "InventoryReserved", "InventoryReleased", "OrderReviewRequired", "PaymentProcessed"])
        check(metric("payment-service", "simulation_payments_outcomes_total", outcome="failed") == 0
              and metric("payment-service", "simulation_payments_outcomes_total", outcome="succeeded") == 1,
              "late payment success is not mislabeled as a failed payment")
        for service in sorted(services):
            for name, tags, value in samples(scrape(service)):
                if name.startswith("simulation_"):
                    assert set(tags) <= {"service", "outcome", "operation", "reason", "method", "le"}, (name, tags)
            check(True, f"{service} custom metrics avoid correlation/entity labels")
            relevant = [row for row in rows(service) if str(row.get("correlationId", "")).startswith(run_id)]
            check(any(all(key in row for key in ("@timestamp", "level", "message", "operation", "serviceName"))
                      and row["serviceName"] == service for row in relevant),
                  f"{service} structured logs preserve service and request context")
        wait_scrapes(time.time())
        check(float(query('sum(simulation_orders_outcomes_total{outcome="review_required"})')[0]["value"][1]) == 1,
              "Prometheus collected timeout telemetry for future detection")
        print(f"PASS: Step 4 verification - {len(checks)} checks. Logs: {log_dir}", flush=True)
    except Exception as error:
        print(f"FAIL: {error}. Logs: {log_dir}", flush=True)
        raise
    finally:
        for service in list(processes):
            stop(service)
        for handle in handles:
            handle.close()
        print("Stopped owned Java processes. Stop containers with docker compose --profile monitoring down.",
              "Logs:", log_dir, flush=True)


if __name__ == "__main__":
    main()
