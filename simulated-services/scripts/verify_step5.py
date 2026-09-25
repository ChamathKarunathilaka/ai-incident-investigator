"""Step 5 live checks. Requires built JVM jars, Kafka and Prometheus.
Owns temporary JVMs; runs Step 4/3/2 regressions by default and stops Compose.
Use --skip-regressions to leave infrastructure running after Step 5 alone.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulated-services"
PORTS = {"user-service": 8082, "order-service": 8083, "payment-service": 8084,
         "inventory-service": 8085, "event-observer": 8086, "backend": 8081}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-regressions", action="store_true")
    args = parser.parse_args()
    logdir = Path(tempfile.mkdtemp(prefix="ai-investigator-step5-"))
    run = "step5-" + uuid.uuid4().hex
    processes, handles, paths, checks = {}, [], {}, []
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def check(ok, message):
        if not ok:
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
                raise AssertionError(f"{url}: {response.status} != {expected}: {body}")
            if correlation and response.headers.get("X-Correlation-ID") != correlation:
                raise AssertionError("Correlation header changed")
            return json.loads(body) if body else None

    def http(service, path, data=None, expected=200, correlation=None):
        return fetch(f"http://127.0.0.1:{PORTS[service]}{path}", data, expected, correlation)

    def eventually(predicate, message, timeout=65):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = predicate()
            if result:
                check(True, message)
                return result
            time.sleep(.5)
        raise AssertionError(message)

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
        path = logdir / f"{service}-{len(handles)}.log"
        paths.setdefault(service, []).append(path)
        handle = path.open("w", encoding="utf-8")
        handles.append(handle)
        settings = {"server.port": PORTS[service], "server.address": "0.0.0.0",
                    "spring.kafka.bootstrap-servers": "localhost:9092", "events.topic": "incident-events",
                    "events.enabled": "true"}
        if service == "inventory-service":
            settings["inventory.initial-stock"] = 100
        if service == "payment-service":
            settings.update({"simulation.force-failure": "false", "simulation.failure-rate": 0, "simulation.latency-ms": 0})
        if service == "order-service":
            settings.update({"downstream.inventory-url": "http://127.0.0.1:8085",
                             "downstream.payment-url": "http://127.0.0.1:8084",
                             "downstream.connect-timeout-ms": 500, "downstream.read-timeout-ms": 1500})
        if service in ("backend", "event-observer"):
            settings.update({"server.address": "127.0.0.1", "spring.kafka.consumer.group-id": run + "-" + service})
        if service == "backend":
            settings.update({"incident-detection.enabled": "true", "incident-detection.evaluation-interval-ms": 1000,
                             "incident-detection.window-seconds": 20, "incident-detection.minimum-requests": 3,
                             "incident-detection.latency-threshold-ms": 600,
                             "incident-detection.unhealthy-duration-ms": 6000,
                             "incident-detection.error-rate-threshold": .2,
                             "incident-detection.payment-failure-threshold": 3,
                             "incident-detection.inventory-failure-threshold": 3,
                             "incident-detection.order-failure-threshold": 3,
                             "incident-detection.downstream-failure-threshold": 3,
                             "incident-detection.telemetry-freshness-ms": 10000,
                             "incident-detection.prometheus-url": "http://127.0.0.1:9090"})
        settings.update(overrides)
        project = ROOT / "backend" if service == "backend" else SIM / service
        command = ["java", "-jar", str(project / "target" / f"{service}-0.1.0-SNAPSHOT.jar")]
        command += [f"--{key}={value}" for key, value in settings.items()]
        processes[service] = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT,
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        deadline = time.monotonic() + 50
        while time.monotonic() < deadline:
            if processes[service].poll() is not None:
                raise RuntimeError(f"{service} exited: {path}")
            try:
                endpoint = "/api/health" if service == "backend" else "/actuator/health"
                if http(service, endpoint).get("status") == "UP":
                    check(True, service + " starts and health is UP")
                    return
            except OSError:
                pass
            time.sleep(.2)
        raise TimeoutError(service)

    def incidents():
        return http("backend", "/api/incidents")

    def active(kind, service):
        return [i for i in incidents() if i["incidentType"] == kind
                and i["affectedService"] == service and i["status"] == "OPEN"]

    def detected(kind, service):
        return eventually(lambda: active(kind, service), kind + " detected for " + service)[0]

    def resolved(incident):
        return eventually(lambda: http("backend", "/api/incidents/" + incident["incidentId"])["status"] == "RESOLVED",
                          incident["incidentType"] + " resolves after recovery/window expiry")

    def records():
        rows = []
        for path in paths.get("event-observer", []):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return rows

    def event_seen(kind, incident):
        return any(row.get("operation") == "EVENT_RECEIVED" and row.get("eventType") == kind
                   and row.get("entityId") == incident["incidentId"] for row in records())

    try:
        for service, port in PORTS.items():
            project = ROOT / "backend" if service == "backend" else SIM / service
            if not (project / "target" / f"{service}-0.1.0-SNAPSHOT.jar").exists():
                raise RuntimeError("Build " + service + " first")
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError(f"Port {port} occupied; stop manually running project services")
        # Prometheus and Kafka must be real, not skipped.
        opener.open("http://127.0.0.1:9090/-/ready", timeout=5).close()
        with socket.create_connection(("localhost", 9092), timeout=5):
            pass
        for service in ("event-observer", "user-service", "inventory-service", "payment-service", "order-service"):
            start(service)
        def targets_up():
            # Filtered by job: Step 9 added a second, additive scrape job
            # (simulated-services-docker, for the containerized stack - see
            # docs/docker-ci-cd.md) to the same prometheus.yml, so
            # /api/v1/targets now legitimately lists 8 targets total, not 4.
            all_targets = fetch("http://127.0.0.1:9090/api/v1/targets")["data"]["activeTargets"]
            targets = [t for t in all_targets if t["labels"].get("job") == "simulated-services"]
            return len(targets) == 4 and all(t["health"] == "up" for t in targets)
        eventually(targets_up, "Prometheus scrapes all four services")
        # Exclude old samples and events retained from earlier runs.
        time.sleep(21)
        start("backend")
        user = http("user-service", "/api/users", {"name": "Step Five", "email": "step5@example.test"}, 201, run)
        body = {"userId": user["id"], "productId": "SKU-001", "quantity": 1, "amount": 25}
        for _ in range(3):
            http("order-service", "/api/orders", body, 201, run + "-normal")
        for _ in range(12):
            check_no_incident = incidents()
            if check_no_incident:
                raise AssertionError("False incident during normal operation: " + str(check_no_incident))
            time.sleep(1)
        check(True, "normal traffic produces no incidents across multiple evaluation cycles")
        http("backend", "/api/incidents/" + str(uuid.uuid4()), expected=404)
        http("backend", "/api/incidents/not-a-uuid", expected=400)
        check(True, "incident API returns 404 for unknown ID and 400 for malformed ID")

        stop("payment-service")
        start("payment-service", **{"simulation.force-failure": "true"})
        for n in range(3):
            http("order-service", "/api/orders", body, 422, run + "-payment-" + str(n))
        payment = detected("PAYMENT_FAILURE", "payment-service")
        order = detected("ORDER_FAILURE", "order-service")
        check(payment["severity"] == "HIGH" and payment["source"] == "KAFKA"
              and payment["correlationId"].startswith(run + "-payment-"), "business incident severity/source/correlation are correct")
        evidence = http("backend", "/api/incidents/" + payment["incidentId"] + "/evidence")
        check(any(e["eventId"] and e["correlationId"].startswith(run) for e in evidence),
              "incident evidence retains Kafka event IDs and request correlation")
        eventually(lambda: event_seen("IncidentDetected", payment), "real Kafka observer receives IncidentDetected")
        time.sleep(4)
        check(len([i for i in incidents() if i["incidentType"] == "PAYMENT_FAILURE"]) == 1
              and active("PAYMENT_FAILURE", "payment-service")[0]["incidentId"] == payment["incidentId"],
              "repeated evaluation retains one active incident")
        stop("payment-service")
        start("payment-service")
        resolved(payment)
        resolved(order)
        eventually(lambda: event_seen("IncidentResolved", payment), "real Kafka observer receives IncidentResolved")

        for n in range(3):
            http("order-service", "/api/orders", {**body, "quantity": 10000}, 409, run + "-inventory-" + str(n))
        inventory = detected("INVENTORY_FAILURE", "inventory-service")
        check(inventory["correlationId"].startswith(run + "-inventory-"), "inventory evidence preserves correlation")
        resolved(inventory)

        stop("user-service")
        unavailable = detected("SERVICE_UNAVAILABLE", "user-service")
        check(unavailable["severity"] == "CRITICAL" and unavailable["source"] == "PROMETHEUS",
              "unavailability records scrape evidence with critical severity")
        time.sleep(3)
        check(len([i for i in incidents() if i["incidentType"] == "SERVICE_UNAVAILABLE"
                   and i["affectedService"] == "user-service"]) == 1, "persistent unavailability does not create an incident storm")
        start("user-service")
        resolved(unavailable)

        stop("payment-service")
        start("payment-service", **{"simulation.latency-ms": 900})
        payment_body = {"userId": user["id"], "orderId": str(uuid.uuid4()), "amount": 10}
        # Establish a counter baseline before generating the measured burst.
        http("payment-service", "/api/payments", payment_body, 201, run + "-warm")
        time.sleep(6)
        for n in range(5):
            http("payment-service", "/api/payments", payment_body, 201, run + "-latency")
        latency = detected("HIGH_LATENCY", "payment-service")
        check(latency["evidence"][0]["value"] > 600, "latency evidence contains measured mean milliseconds")
        stop("payment-service")
        start("payment-service")
        resolved(latency)

        # Timeouts produce actual 504 responses and downstream failures.
        stop("payment-service")
        start("payment-service", **{"simulation.latency-ms": 2200})
        http("order-service", "/api/orders", body, 504, run + "-timeout-warm")
        time.sleep(6)
        for n in range(5):
            http("order-service", "/api/orders", body, 504, run + "-timeout-" + str(n))
        errors = detected("HIGH_ERROR_RATE", "order-service")
        downstream = detected("DOWNSTREAM_FAILURE", "order-service")
        check(downstream["downstreamService"] == "payment-service", "downstream incident identifies payment dependency")
        check(errors["evidence"][0]["value"] > .2, "error-rate incident records measured HTTP 5xx fraction")
        stop("payment-service")
        start("payment-service")
        resolved(errors)
        resolved(downstream)
        eventually(lambda: not http("backend", "/api/incidents/active"), "all incidents resolve after healthy recovery")
        lifecycle = [r for r in records() if r.get("eventType") in ("IncidentDetected", "IncidentResolved")
                     and r.get("sourceService") == "incident-detector"]
        check(all(r.get("eventId") and r.get("correlationId") and r.get("schemaVersion") == 1 for r in lifecycle),
              "incident lifecycle events retain the versioned envelope")
        print(f"PASS: Step 5 verification - {len(checks)} checks. Logs: {logdir}", flush=True)
    finally:
        for service in list(processes):
            stop(service)
        for handle in handles:
            handle.close()
        print("Stopped all owned Java processes. Logs:", logdir, flush=True)

    if not args.skip_regressions:
        for script, extra in (("verify_step4.py", []), ("verify_step3.py", ["--check-outage"])):
            subprocess.run([sys.executable, str(SIM / "scripts" / script), *extra], cwd=ROOT, check=True)
        subprocess.run(["docker", "compose", "--profile", "monitoring", "down"], cwd=SIM, check=True)
        subprocess.run([sys.executable, str(SIM / "scripts" / "verify_step2.py")], cwd=ROOT, check=True)
        print("PASS: Step 5 and all Step 2/3/4 regressions completed; containers stopped.", flush=True)


if __name__ == "__main__":
    main()
