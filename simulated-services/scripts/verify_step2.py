"""Build jars first, then run: python simulated-services/scripts/verify_step2.py.

Uses only the Python standard library. Starts its own Java processes on loopback,
checks real HTTP behavior and JSON logs, and stops every process in a finally block.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-port", type=int, default=8082)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    ports = {name: args.base_port + offset for offset, name in enumerate(
        ("user", "order", "payment", "inventory"))}
    if not 1024 <= args.base_port <= 65532:
        raise ValueError("Base port must be between 1024 and 65532")
    for name, port in ports.items():
        jar = root / f"{name}-service/target/{name}-service-0.1.0-SNAPSHOT.jar"
        if not jar.is_file():
            raise RuntimeError(f"Build {name}-service with Maven first")
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} is occupied; choose --base-port")
    log_dir = Path(tempfile.mkdtemp(prefix="ai-investigator-step2-"))
    processes = {}
    handles = []
    paths = []
    checks = []
    correlation = "step2-" + uuid.uuid4().hex
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def check(condition, message):
        if not condition:
            raise AssertionError(message)
        checks.append(message)
        print("PASS:", message, flush=True)

    def request(name, path, data=None, expected=200, request_id=correlation):
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{ports[name]}{path}", data=body,
            headers={"Content-Type": "application/json", "X-Correlation-ID": request_id})
        try:
            response = opener.open(req, timeout=8)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            result = json.load(response)
            if response.status != expected:
                raise AssertionError(f"{name} {path}: expected {expected}, got {response.status}: {result}")
            if response.headers.get("X-Correlation-ID") != request_id:
                raise AssertionError(f"Missing correlation header: {name}")
            return result

    def stop(name):
        process = processes.pop(name, None)
        if process is not None:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

    def start(name, *settings):
        log_path = log_dir / f"{name}-{len(paths)}.log"
        paths.append((name, log_path))
        handle = log_path.open("w", encoding="utf-8")
        handles.append(handle)
        command = [
            "java", "-jar", str(root / f"{name}-service/target/{name}-service-0.1.0-SNAPSHOT.jar"),
            f"--server.port={ports[name]}", "--server.address=127.0.0.1",
        ]
        if name == "inventory":
            command += ["--inventory.initial-stock=10"]
        if name == "payment":
            command += ["--simulation.latency-ms=0", "--simulation.failure-rate=0",
                        "--simulation.force-failure=false"]
        if name == "order":
            command += [
                f"--downstream.inventory-url=http://127.0.0.1:{ports['inventory']}",
                f"--downstream.payment-url=http://127.0.0.1:{ports['payment']}",
                "--downstream.connect-timeout-ms=500", "--downstream.read-timeout-ms=500",
            ]
        # Replace defaults, since repeated Spring command-line options become lists.
        for setting in settings:
            key = setting.split("=", 1)[0] + "="
            command = [part for part in command if not part.startswith(key)]
            command.append(setting)
        processes[name] = subprocess.Popen(
            command, stdout=handle, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if processes[name].poll() is not None:
                raise RuntimeError(f"{name} exited; inspect {log_path}")
            try:
                health = request(name, "/actuator/health")
                if health.get("status") == "UP":
                    check(True, f"{name} started and health is UP")
                    return
            except (OSError, ValueError):
                time.sleep(0.2)
        raise TimeoutError(f"{name} did not start; inspect {log_path}")

    def stock():
        return request("inventory", "/api/inventory/SKU-001")["availableQuantity"]

    def logs(name):
        result = []
        for service, path in paths:
            if service == name:
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        result.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        return result

    try:
        for name in ports:
            start(name)
        user = request("user", "/api/users", {"name": "Step Two", "email": "step2@example.test"}, 201)
        check(request("user", f"/api/users/{user['id']}")["id"] == user["id"], "user creation and lookup")
        check(any(item["id"] == user["id"] for item in request("user", "/api/users")), "user list")
        request("user", "/api/users", {"name": "", "email": "invalid"}, 400)
        request("user", f"/api/users/{uuid.uuid4()}", expected=404)
        check(True, "invalid and missing users return safe errors")
        check(stock() == 10, "inventory seeded with ten units")
        reservation_id = str(uuid.uuid4())
        reserve = {"reservationId": reservation_id, "quantity": 10}
        check(request("inventory", "/api/inventory/SKU-001/reserve", reserve)["availableQuantity"] == 0,
              "inventory can be exhausted")
        request("inventory", "/api/inventory/SKU-001/reserve",
                {"reservationId": str(uuid.uuid4()), "quantity": 1}, 409)
        for _ in range(2):
            request("inventory", "/api/inventory/SKU-001/release", {"reservationId": reservation_id})
        check(stock() == 10, "release restores stock exactly once")
        request("inventory", "/api/inventory/UNKNOWN", expected=404)
        payment_request = {"orderId": str(uuid.uuid4()), "userId": user["id"], "amount": 25.00}
        payment = request("payment", "/api/payments", payment_request, 201)
        check(request("payment", f"/api/payments/{payment['id']}")["status"] == "SUCCEEDED",
              "payment creation and lookup")
        order_request = {"userId": user["id"], "productId": "SKU-001", "quantity": 2, "amount": 25.00}
        request("order", "/api/orders", {**order_request, "quantity": 1.5}, 400)
        check(stock() == 10, "fractional quantity rejected before inventory changes")
        order = request("order", "/api/orders", order_request, 201)
        check(order["status"] == "COMPLETED" and stock() == 8, "successful order reserves stock and pays")
        check(request("order", f"/api/orders/{order['id']}")["status"] == "COMPLETED", "order lookup")
        failed = request("order", "/api/orders", {**order_request, "quantity": 100}, 409)
        check(failed["status"] == "REJECTED" and stock() == 8, "inventory failure rejects order")
        stop("payment")
        start("payment", "--simulation.force-failure=true")
        failed = request("order", "/api/orders", order_request, 422)
        check(failed["failureCode"] == "PAYMENT_REJECTED" and failed["inventoryStatus"] == "RELEASED"
              and stock() == 8, "forced payment failure rolls inventory back")
        stop("payment")
        start("payment", "--simulation.latency-ms=250")
        before = time.monotonic()
        request("payment", "/api/payments", payment_request, 201)
        check(time.monotonic() - before >= 0.23, "configured payment latency is observable")
        stop("payment")
        start("payment", "--simulation.failure-rate=0.25")
        sequence = [request("payment", "/api/payments", payment_request, 422 if i == 4 else 201)["status"]
                    for i in range(1, 5)]
        check(sequence == ["SUCCEEDED", "SUCCEEDED", "SUCCEEDED", "FAILED"], "25 percent rate is deterministic")
        stop("payment")
        start("payment", "--simulation.latency-ms=2000")
        uncertain = request("order", "/api/orders", order_request, 504)
        check(uncertain["failureCode"] == "PAYMENT_UNCERTAIN" and uncertain["status"] == "REVIEW_REQUIRED"
              and uncertain["inventoryStatus"] == "RELEASED" and stock() == 8,
              "real HTTP payment timeout returns 504 and compensates inventory")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if any(row.get("orderId") == uncertain["id"] and row.get("paymentStatus") == "SUCCEEDED"
                   for row in logs("payment")):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Expected late payment completion in logs")
        check(True, "logs expose late payment completion after caller timeout")
        for name in ("user", "order", "inventory", "payment"):
            rows = [row for row in logs(name) if row.get("correlationId") == correlation]
            entity_key = "reservationId" if name == "inventory" else "orderId"
            traced = bool(rows) if name == "user" else any(row.get(entity_key) == order["id"] for row in rows)
            check(traced, f"{name} logs preserve cross-service correlation ID")
            check(any(all(key in row for key in ("@timestamp", "level", "service", "operation", "message"))
                      and row["service"] == f"{name}-service" for row in rows),
                  f"{name} emits structured application logs")
        check(any(row.get("operation") == "CREATE_ORDER" and "durationMs" in row
                  for row in logs("order")), "order logs include operation duration and entity IDs")
        print(f"Verified {len(checks)} checks. Logs: {log_dir}", flush=True)
    finally:
        for name in list(processes):
            stop(name)
        for handle in handles:
            handle.close()
        print("Stopped all verification processes. Logs:", log_dir, flush=True)


if __name__ == "__main__":
    main()
