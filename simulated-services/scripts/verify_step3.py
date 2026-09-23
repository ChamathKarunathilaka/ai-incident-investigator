"""Verify real Kafka delivery and the existing HTTP workflow.
Build all five Java applications, start Kafka with docker compose up -d, then run
python simulated-services/scripts/verify_step3.py [--check-outage].
No third-party Python packages are used. Only Java processes started here are stopped.
"""
import argparse
from collections import Counter
from datetime import datetime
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
    parser.add_argument("--check-outage", action="store_true",
                        help="Temporarily stop this Compose broker, then restore it")
    args = parser.parse_args()
    if not 1024 <= args.base_port <= 65531:
        raise ValueError("Base port must be between 1024 and 65531")
    root = Path(__file__).resolve().parents[1]
    ports = {name: args.base_port + i for i, name in enumerate(
        ("user-service", "order-service", "payment-service", "inventory-service", "event-observer"))}
    run_id = "step3-" + uuid.uuid4().hex
    logs_dir = Path(tempfile.mkdtemp(prefix="ai-investigator-step3-"))
    processes, handles, log_paths = {}, [], {}
    checks = []
    broker_stopped = False
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def check(condition, message):
        if not condition:
            raise AssertionError(message)
        checks.append(message)
        print("PASS:", message, flush=True)

    def compose(*arguments, timeout=45):
        return subprocess.run(["docker", "compose", "-f", str(root / "docker-compose.yml"), *arguments],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)

    def cli(tool, *arguments):
        result = compose("exec", "-T", "kafka", "/opt/kafka/bin/" + tool,
                         "--bootstrap-server", "kafka:19092", *arguments)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    def http(name, path, data=None, expected=200, correlation=run_id):
        headers = {"Content-Type": "application/json"}
        if correlation is not None:
            headers["X-Correlation-ID"] = correlation
        req = urllib.request.Request(f"http://127.0.0.1:{ports[name]}{path}",
                                     data=None if data is None else json.dumps(data).encode(), headers=headers)
        try:
            response = opener.open(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = json.load(response)
            if response.status != expected:
                raise AssertionError(f"{name} {path}: expected {expected}, got {response.status}: {body}")
            returned = response.headers.get("X-Correlation-ID")
            if name != "event-observer":
                if correlation is None:
                    uuid.UUID(returned)
                elif returned != correlation:
                    raise AssertionError("HTTP correlation ID changed")
            return body, returned

    def log_rows(name):
        result = []
        for path in log_paths.get(name, []):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    result.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return result

    def stop(name):
        process = processes.pop(name, None)
        if process:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

    def start(name, *overrides):
        path = logs_dir / f"{name}-{len(handles)}.log"
        log_paths.setdefault(name, []).append(path)
        handle = path.open("w", encoding="utf-8")
        handles.append(handle)
        settings = {"server.port": str(ports[name]), "server.address": "127.0.0.1",
                    "logging.level.root": "INFO", "logging.level.org.springframework": "INFO"}
        if name != "user-service":
            settings["spring.kafka.bootstrap-servers"] = "localhost:9092"
        if name in ("order-service", "inventory-service", "payment-service"):
            settings.update({"events.enabled": "true", "events.topic": "incident-events"})
        if name == "order-service":
            settings.update({
                "downstream.inventory-url": f"http://127.0.0.1:{ports['inventory-service']}",
                "downstream.payment-url": f"http://127.0.0.1:{ports['payment-service']}",
                "downstream.connect-timeout-ms": "1000", "downstream.read-timeout-ms": "3000"})
        if name == "inventory-service":
            settings["inventory.initial-stock"] = "10"
        if name == "payment-service":
            settings.update({"simulation.force-failure": "false", "simulation.failure-rate": "0",
                             "simulation.latency-ms": "0"})
        if name == "event-observer":
            settings.update({"spring.kafka.consumer.group-id": run_id, "events.topic": "incident-events"})
        for override in overrides:
            key, value = override.split("=", 1)
            settings[key] = value
        command = ["java", "-jar", str(root / name / "target" / f"{name}-0.1.0-SNAPSHOT.jar")]
        command += [f"--{key}={value}" for key, value in settings.items()]
        processes[name] = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if processes[name].poll() is not None:
                raise RuntimeError(f"{name} exited: inspect {path}")
            try:
                body, _ = http(name, "/actuator/health")
                if body.get("status") == "UP":
                    check(True, f"{name} starts and health is UP")
                    return
            except OSError:
                pass
            time.sleep(0.2)
        raise TimeoutError(f"{name} did not start")

    def observed(correlation):
        return [row for row in log_rows("event-observer")
                if row.get("operation") == "EVENT_RECEIVED" and row.get("correlationId") == correlation]

    def wait_events(correlation, expected):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            rows = observed(correlation)
            if Counter(row["eventType"] for row in rows) == Counter(expected):
                return rows
            time.sleep(0.2)
        raise AssertionError(f"Expected {expected}, observed {[row['eventType'] for row in observed(correlation)]}")

    try:
        for name, port in ports.items():
            if not (root / name / "target" / f"{name}-0.1.0-SNAPSHOT.jar").is_file():
                raise RuntimeError(f"Build {name} first")
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError(f"Port {port} occupied; stop services or use --base-port")
        with socket.create_connection(("localhost", 9092), timeout=5):
            pass
        cli("kafka-topics.sh", "--list")
        check(True, "real Kafka broker responds to its Admin API")
        cli("kafka-topics.sh", "--create", "--if-not-exists", "--topic", "incident-events",
            "--partitions", "3", "--replication-factor", "1")
        description = cli("kafka-topics.sh", "--describe", "--topic", "incident-events")
        check("PartitionCount: 3" in description and "ReplicationFactor: 1" in description,
              "incident-events has three partitions and replication factor one")
        for name in ("event-observer", "user-service", "inventory-service", "payment-service", "order-service"):
            start(name)
        user, _ = http("user-service", "/api/users",
                       {"name": "Kafka Demo", "email": "kafka@example.test"}, 201)
        request = {"userId": user["id"], "productId": "SKU-001", "quantity": 2, "amount": 25.00}
        scenarios = []
        success_types = ["OrderCreated", "InventoryReserved", "PaymentProcessed", "OrderCompleted"]
        order, corr = http("order-service", "/api/orders", request, 201, run_id + "-success")
        check(order["status"] == "COMPLETED", "successful synchronous HTTP order")
        scenarios.append((corr, order["id"], success_types))
        rows = wait_events(corr, success_types)
        check(len(rows) == 4, "observer receives four success events from real Kafka")
        order, corr = http("order-service", "/api/orders", request, 201, None)
        scenarios.append((corr, order["id"], success_types))
        wait_events(corr, success_types)
        check(True, "generated HTTP correlation ID survives event production and consumption")
        before, _ = http("inventory-service", "/api/inventory/SKU-001")
        stop("payment-service")
        start("payment-service", "simulation.force-failure=true")
        rejected, corr = http("order-service", "/api/orders", request, 422, run_id + "-payment-failure")
        after, _ = http("inventory-service", "/api/inventory/SKU-001")
        check(rejected["status"] == "REJECTED" and rejected["inventoryStatus"] == "RELEASED"
              and before == after, "payment rejection still compensates inventory")
        failure_types = ["OrderCreated", "InventoryReserved", "PaymentFailed", "InventoryReleased", "OrderRejected"]
        scenarios.append((corr, rejected["id"], failure_types))
        wait_events(corr, failure_types)
        check(True, "observer receives payment failure and compensation events")
        rejected, corr = http("order-service", "/api/orders", {**request, "quantity": 100},
                              409, run_id + "-inventory-failure")
        check(rejected["failureCode"] == "INVENTORY_REJECTED", "insufficient stock still rejects order")
        inventory_types = ["OrderCreated", "InventoryReservationFailed", "OrderRejected"]
        scenarios.append((corr, rejected["id"], inventory_types))
        wait_events(corr, inventory_types)
        check(True, "observer receives inventory failure events without payment events")

        # Independently read actual broker records; observer logs alone are not the producer proof.
        result = compose("exec", "-T", "kafka", "/opt/kafka/bin/kafka-console-consumer.sh",
                         "--bootstrap-server", "kafka:19092", "--topic", "incident-events",
                         "--from-beginning", "--group", run_id + "-raw", "--timeout-ms", "5000")
        (logs_dir / "kafka-records.jsonl").write_text(result.stdout, encoding="utf-8")
        if result.returncode != 0 and "TimeoutException" not in result.stderr:
            raise RuntimeError("Raw Kafka consumer failed: " + result.stderr)
        messages = []
        for line in result.stdout.splitlines():
            if line.strip():
                messages.append(json.loads(line))
        required = {"schemaVersion", "eventId", "eventType", "timestamp", "correlationId",
                    "serviceName", "entityId", "data"}
        for correlation, order_id, expected in scenarios:
            events = [event for event in messages if event.get("correlationId") == correlation]
            check(Counter(event["eventType"] for event in events) == Counter(expected),
                  f"broker records contain exactly the expected events for {correlation}")
            for event in events:
                assert required <= event.keys(), event
                uuid.UUID(event["eventId"])
                assert event["schemaVersion"] == 1 and isinstance(event["data"], dict)
                datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
                assert event["entityId"] and event["serviceName"] in {
                    "order-service", "inventory-service", "payment-service"}
                if event["serviceName"] != "payment-service":
                    assert event["entityId"] == order_id
                else:
                    assert event["data"]["orderId"] == order_id
                assert "stackTrace" not in event and "exception" not in event["data"]
            check(True, "JSON metadata, entity linkage, payload and correlation are valid")
            by_time = sorted(events, key=lambda event: datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")))
            check([event["eventType"] for event in by_time] == expected,
                  "business event sequence reconstructs correctly from local timestamps")
            received = observed(correlation)
            check({event["eventId"] for event in events} == {row["eventId"] for row in received},
                  "observer deserialized the same event IDs independently read from Kafka")
            check(len({row["partition"] for row in received}) == 1,
                  "one workflow correlation key maps to one partition")

        if args.check_outage:
            result = compose("stop", "kafka")
            if result.returncode:
                raise RuntimeError(result.stderr)
            broker_stopped = True
            # Start fresh producers with an unavailable broker, preserving in-memory HTTP behavior.
            for name in ("order-service", "payment-service", "inventory-service"):
                stop(name)
                start(name)
            outage_corr = run_id + "-outage"
            before_time = time.monotonic()
            order, _ = http("order-service", "/api/orders", request, 201, outage_corr)
            check(order["status"] == "COMPLETED" and time.monotonic() - before_time < 5,
                  "services start and HTTP order completes while Kafka is down")
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                failed = [row for name in ("order-service", "inventory-service", "payment-service")
                          for row in log_rows(name) if row.get("operation") == "EVENT_PUBLISH_FAILED"
                          and row.get("correlationId") == outage_corr]
                if len(failed) >= 4:
                    break
                time.sleep(0.2)
            check(len(failed) >= 4, "all outage publication failures are logged with correlation")
            check(not observed(outage_corr), "observer does not falsely claim undelivered outage events")
        else:
            print("SKIP: Kafka outage check (enable with --check-outage)", flush=True)
        print(f"PASS: Step 3 end-to-end verification - {len(checks)} checks. Logs: {logs_dir}", flush=True)
    except Exception as error:
        print(f"FAIL: {error}. Logs: {logs_dir}", flush=True)
        raise
    finally:
        for name in list(processes):
            stop(name)
        for handle in handles:
            handle.close()
        if broker_stopped:
            result = compose("start", "kafka")
            if result.returncode:
                raise RuntimeError("Could not restore the Kafka broker: " + result.stderr)
        print("Stopped all owned Java processes. Kafka lifecycle: docker compose down. Logs:", logs_dir, flush=True)


if __name__ == "__main__":
    main()
