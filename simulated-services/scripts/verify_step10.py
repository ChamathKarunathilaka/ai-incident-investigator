"""Real Step 10 fault scenarios against the full-stack Compose profile.

Owns a previously stopped stack; refuses occupied ports or running containers.
Uses existing failure controls and unchanged detector defaults. No paid LLM calls.
Writes a JSON report even on failure, restores faults, and removes owned containers
without removing named volumes. Run from the repository root with Python 3.12+.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "simulated-services/docker-compose.yml"
PORTS = {"backend": 8081, "ai-service": 8000, "frontend": 5173,
         "user-service": 8082, "order-service": 8083, "payment-service": 8084,
         "inventory-service": 8085, "event-observer": 8086}
SERVICES = ["user-service", "order-service", "payment-service", "inventory-service"]
ORIGIN = "http://127.0.0.1:5173"


def poll(predicate, description, timeout=150, interval=2):
    """Retry transport failures, but never swallow assertion/contract failures."""
    deadline = time.monotonic() + timeout
    last = "condition remained false"
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            last = type(error).__name__
        time.sleep(min(interval, max(0, deadline - time.monotonic())))
    raise AssertionError(f"Timed out after {timeout}s: {description} ({last})")


def incident_key(row):
    return row["incidentType"], row["affectedService"], row.get("downstreamService")


def unique_active(rows):
    keys = [incident_key(row) for row in rows if row["status"] == "OPEN"]
    return len(keys) == len(set(keys))


def correlated_event(rows, kind, correlation):
    return any(row.get("operation") == "EVENT_RECEIVED" and row.get("eventType") == kind
               and row.get("correlationId") == correlation and row.get("eventId") for row in rows)


class Suite:
    def __init__(self, report: Path, frontend_port=5173):
        global ORIGIN
        PORTS["frontend"] = frontend_port
        ORIGIN = f"http://127.0.0.1:{frontend_port}"
        self.report_path = report
        self.run_id = "step10-" + uuid.uuid4().hex[:12]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.report = {"run_id": self.run_id, "started_at": datetime.now(timezone.utc).isoformat(),
                       "status": "RUNNING", "checks": [], "scenarios": {}, "artifacts": {},
                       "thresholds": "unchanged application defaults", "browser_pixels": "NOT VERIFIED"}
        self.override = None
        self.owned = False
        self.settings = {"services": {
            "payment-service": {"environment": {"SIMULATED_FORCE_FAILURE": "false",
                "SIMULATED_FAILURE_RATE": "0", "SIMULATED_LATENCY_MS": "0"}},
            "ai-service": {"environment": {"LLM_PROVIDER": "openai", "LLM_API_KEY": ""}},
        }}
        if frontend_port != 5173:
            # Compose !override replaces the published ports instead of merging them.
            self.settings["services"]["frontend"] = {"ports": [f"127.0.0.1:{frontend_port}:80"]}
            origins = f"{ORIGIN},http://127.0.0.1:5173,http://localhost:5173"
            self.settings["services"]["backend"] = {"environment": {"CORS_ALLOWED_ORIGINS": origins}}
            self.settings["services"]["ai-service"]["environment"]["CORS_ALLOWED_ORIGINS"] = origins
        self.report["frontend_origin"] = ORIGIN

    def check(self, condition, message):
        if not condition:
            raise AssertionError(message)
        self.report["checks"].append(message)
        print("PASS:", message, flush=True)

    def wait(self, predicate, message, timeout=150):
        result = poll(predicate, message, timeout)
        self.check(True, message)
        return result

    def compose(self, *args, timeout=600, required=True):
        command = ["docker", "compose", "-f", str(COMPOSE)]
        if self.override:
            content = json.dumps(self.settings).replace('"ports": [', '"ports": !override [')
            self.override.write_text(content, encoding="utf-8")
            command += ["-f", str(self.override)]
        command += ["--profile", "full-stack", *args]
        env = dict(os.environ)
        env.update(LLM_API_KEY="", LLM_PROVIDER="openai", SIMULATED_FORCE_FAILURE="false",
                   SIMULATED_FAILURE_RATE="0", SIMULATED_LATENCY_MS="0")
        result = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=timeout)
        if required and result.returncode:
            # Do not echo expanded Compose configuration/environment or credentials.
            raise RuntimeError(f"Compose {args[0]} failed, exit {result.returncode}: {result.stderr[-1500:]}")
        return result

    def http(self, service, path, data=None, expected=200, correlation=None, origin=False):
        headers = {"Content-Type": "application/json"}
        if correlation:
            headers["X-Correlation-ID"] = correlation
        if origin:
            headers["Origin"] = ORIGIN
        req = urllib.request.Request(f"http://127.0.0.1:{PORTS[service]}{path}",
                data=None if data is None else json.dumps(data).encode(), headers=headers)
        try:
            response = self.opener.open(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read().decode()
            if response.status != expected:
                raise AssertionError(f"{service}{path}: HTTP {response.status}, expected {expected}")
            if origin and response.headers.get("Access-Control-Allow-Origin") != ORIGIN:
                raise AssertionError(f"Missing dashboard CORS grant: {service}{path}")
            if correlation and response.headers.get("X-Correlation-ID") != correlation:
                raise AssertionError(f"Lost correlation header: {service}{path}")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw

    def query(self, expression):
        url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": expression})
        with self.opener.open(url, timeout=10) as response:
            body = json.load(response)
        assert body["status"] == "success", "Prometheus query failed"
        return body["data"]["result"]

    def metric(self, expression):
        return sum(float(row["value"][1]) for row in self.query(expression))

    def targets_up(self):
        # Both jobs must work: backend/AI currently query simulated-services.
        for job in ("simulated-services", "simulated-services-docker"):
            rows = self.query(f'up{{job="{job}"}}')
            if {r["metric"]["service"] for r in rows} != set(SERVICES):
                return False
            if not all(r["value"][1] == "1" for r in rows):
                return False
        return True

    def healthy(self, services):
        result = self.compose("ps", "--format", "json")
        rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        states = {row["Service"]: row for row in rows}
        return all(states.get(s, {}).get("Health") == "healthy" for s in services)

    def events(self):
        rows = []
        for line in self.compose("logs", "--no-log-prefix", "event-observer").stdout.splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def diagnostics(self, name):
        """Preserve operational fields before recreating containers; omit payloads/config."""
        fields = ("@timestamp", "operation", "eventType", "eventId", "correlationId",
                  "entityId", "partition", "offset", "sourceService")
        snapshot = {}
        for service in ("payment-service", "inventory-service", "event-observer"):
            rows = []
            for line in self.compose("logs", "--no-log-prefix", "--tail", "300", service,
                                     timeout=30, required=False).stdout.splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("operation"):
                    rows.append({field: row[field] for field in fields if field in row})
            snapshot[service] = rows
        self.report.setdefault("diagnostics", {})[name] = snapshot

    def event(self, kind, correlation):
        self.wait(lambda: correlated_event(self.events(), kind, correlation),
                  f"Kafka observer received {kind} for this run's request")

    def incidents(self):
        return self.http("backend", "/api/incidents")

    def find(self, kind, service):
        return next((i for i in self.incidents() if i["incidentType"] == kind
                     and i["affectedService"] == service and i["status"] == "OPEN"), None)

    def detect(self, kind, service):
        row = self.wait(lambda: self.find(kind, service), f"{kind} detected for {service}")
        self.report["artifacts"][kind + ":" + row["incidentId"]] = row
        return row

    def detail(self, row):
        return self.http("backend", "/api/incidents/" + row["incidentId"], origin=True)

    def resolved(self, row):
        self.wait(lambda: self.detail(row)["status"] == "RESOLVED",
                  row["incidentType"] + " resolves after real recovery")

    def clear(self):
        self.wait(lambda: not self.http("backend", "/api/incidents/active"), "no active incidents after recovery")
        self.wait(self.targets_up, "all four simulator targets are UP in both scrape jobs")

    def payment(self, force=False, latency=0, rate=0):
        self.settings["services"]["payment-service"]["environment"] = {
            "SIMULATED_FORCE_FAILURE": str(force).lower(), "SIMULATED_LATENCY_MS": str(latency),
            "SIMULATED_FAILURE_RATE": str(rate)}
        self.compose("up", "-d", "--no-deps", "payment-service")
        self.wait(lambda: self.healthy(["payment-service"]), "payment container healthy with requested failure controls")

    def order(self, expected=201, quantity=1, label="traffic"):
        correlation = self.run_id + "-" + label + "-" + uuid.uuid4().hex[:8]
        body = self.http("order-service", "/api/orders", {"userId": self.user,
            "productId": "SKU-001", "quantity": quantity, "amount": 25}, expected, correlation)
        return correlation, body

    def direct_payment(self, expected=201):
        return self.http("payment-service", "/api/payments", {"userId": self.user,
            "orderId": str(uuid.uuid4()), "amount": 10}, expected,
            self.run_id + "-direct-" + uuid.uuid4().hex[:8])

    def prediction(self, incident, service):
        result = self.http("ai-service", "/api/ml/root-cause/for-incident/" + incident["incidentId"], origin=True)
        prediction = result["prediction"]
        self.report["artifacts"]["prediction:" + incident["incidentId"]] = result
        self.report["artifacts"]["metric_counts:" + incident["incidentId"]] = self.query(
            'sum by(service)(increase(http_server_requests_seconds_count{job="simulated-services",uri!~"/actuator.*"}[20s]))')
        self.check(prediction["root_cause"] == service and result["ranked_candidates"][0]["service"] == service,
                   f"ML ranks {service} first (received {prediction['root_cause']})")

    def scenario(self, name, action):
        print("\nSCENARIO", name, flush=True)
        self.report["scenarios"][name] = "RUNNING"
        try:
            action()
        except Exception:
            self.report["scenarios"][name] = "FAILED"
            raise
        self.report["scenarios"][name] = "PASS"

    def normal(self):
        for service in PORTS:
            path = "/" if service == "frontend" else "/api/health" if service == "backend" else "/health" if service == "ai-service" else "/actuator/health"
            body = self.http(service, path)
            self.check("AI Incident Investigator" in body if service == "frontend" else body["status"] == "UP",
                       service + " reachable and healthy")
        self.wait(self.targets_up, "Prometheus receives all four simulators' metrics")
        self.user = self.http("user-service", "/api/users", {"name": "Step Ten", "email": self.run_id + "@example.test"}, 201)["id"]
        correlation, order = self.order(label="normal")
        self.check(order["status"] == "COMPLETED", "normal order completes")
        self.event("OrderCompleted", correlation)
        # Observe an entire default rolling window; any false incident fails immediately.
        end = time.monotonic() + 65
        def no_false_incidents():
            assert not self.incidents(), "False incident during normal operation"
            return time.monotonic() >= end
        self.wait(no_false_incidents, "normal traffic creates no incident across a full detection window", 90)

    def payment_failure(self):
        self.payment(force=True)
        for _ in range(5):
            correlation, _ = self.order(422, label="payment")
        self.event("PaymentFailed", correlation)
        self.event("OrderRejected", correlation)
        self.wait(lambda: self.metric('simulation_payments_outcomes_total{job="simulated-services",outcome="failed"}') >= 5,
                  "Prometheus records failed payment business metrics")
        incident = self.detect("PAYMENT_FAILURE", "payment-service")
        self.detect("ORDER_FAILURE", "order-service")
        evidence = self.http("backend", "/api/incidents/" + incident["incidentId"] + "/evidence", origin=True)
        self.check(any(e.get("eventId") and (e.get("correlationId") or "").startswith(self.run_id) for e in evidence),
                   "incident evidence carries this run's Kafka IDs and correlation IDs")
        self.prediction(incident, "payment-service")
        result = self.http("ai-service", "/api/investigations", {"incident_id": incident["incidentId"]}, origin=True)
        self.check(result["generated_by"] == "fallback" and result["provider"] == "none",
                   "I: no-key investigation explicitly uses deterministic fallback")
        self.check(result["likely_root_cause"]["service"] == "payment-service", "fallback identifies payment-service as a hypothesis")
        types = {item["type"] for item in result["evidence"]}
        self.check({"observed", "ml_prediction"} <= types and result["missing_evidence"]
                   and "not a proven cause" in result["likely_root_cause"]["reasoning"],
                   "facts, ML predictions, root-cause hypothesis and missing evidence are distinct")
        self.report["artifacts"]["fallback"] = result
        self.report["scenarios"]["I AI fallback"] = "PASS"
        # Hold the fault across multiple actual updatedAt evaluations, checking every poll.
        first_update = self.detail(incident)["updatedAt"]
        updates = set()
        def deduplicated():
            self.order(422, label="dedup")
            rows = self.incidents()
            assert unique_active(rows), "Duplicate active Incident.Key"
            matching = [i for i in rows if incident_key(i) == incident_key(incident)]
            assert len(matching) == 1 and matching[0]["incidentId"] == incident["incidentId"], "Repeated detection created another incident"
            if matching[0]["updatedAt"] != first_update:
                updates.add(matching[0]["updatedAt"])
            return len(updates) >= 3
        self.wait(deduplicated, "G: persistent failure retains one incident through three further evaluations")
        self.report["scenarios"]["G Deduplication"] = "PASS"
        self.settings["services"]["ai-service"]["environment"]["LLM_PROVIDER"] = "fake"
        self.compose("up", "-d", "--no-deps", "ai-service")
        self.wait(lambda: self.healthy(["ai-service"]), "fake-provider AI service healthy")
        fake = self.http("ai-service", "/api/investigations", {"incident_id": incident["incidentId"]})
        self.check(fake["generated_by"] == "llm" and fake["provider"] == "fake", "fake provider separately exercises LLM response handling, not a real LLM")
        self.settings["services"]["ai-service"]["environment"]["LLM_PROVIDER"] = "openai"
        self.compose("up", "-d", "--no-deps", "ai-service")
        self.wait(lambda: self.healthy(["ai-service"]), "AI service restored to no-key fallback")
        self.payment()
        self.order()
        self.resolved(incident)
        self.clear()
        self.previous_payment = incident

    def recurrence(self):
        self.payment(force=True)
        for _ in range(5):
            self.order(422, label="recurrence")
        new = self.detect("PAYMENT_FAILURE", "payment-service")
        self.check(new["incidentId"] != self.previous_payment["incidentId"]
                   and self.detail(self.previous_payment)["status"] == "RESOLVED", "recurrence gets a new ID; previous incident remains resolved")
        self.payment()
        self.order()
        self.resolved(new)
        self.clear()

    def inventory(self):
        metric = 'simulation_inventory_reservation_failures_total{job="simulated-services",reason="INSUFFICIENT_INVENTORY"}'
        baseline = self.metric(metric)
        for _ in range(5):
            correlation, _ = self.order(409, quantity=10000, label="inventory")
        self.event("InventoryReservationFailed", correlation)
        incident = self.detect("INVENTORY_FAILURE", "inventory-service")
        self.wait(lambda: self.metric(metric) >= baseline + 5,
                  "Prometheus has scraped this inventory failure burst before ML inference")
        self.prediction(incident, "inventory-service")
        self.order()
        self.resolved(incident)
        self.clear()

    def latency(self):
        self.payment(latency=1200)
        self.direct_payment()
        self.wait(lambda: self.metric('http_server_requests_seconds_count{job="simulated-services",service="payment-service",uri="/api/payments"}') >= 1,
                  "Prometheus has a payment counter baseline")
        def drive():
            self.direct_payment()
            return self.find("HIGH_LATENCY", "payment-service")
        incident = self.wait(drive, "D: HIGH_LATENCY detected during injected latency")
        self.check(any(e["value"] > e["threshold"] >= 1000 for e in incident["evidence"]),
                   "latency evidence contains measured milliseconds above unchanged threshold")
        self.payment()
        self.direct_payment()
        self.resolved(incident)
        self.clear()

    def unavailable(self):
        self.compose("stop", "user-service")
        self.wait(lambda: self.metric('up{job="simulated-services",service="user-service"}') == 0,
                  "stopped user service has a failed Prometheus scrape")
        incident = self.detect("SERVICE_UNAVAILABLE", "user-service")
        self.check(incident["source"] == "PROMETHEUS" and any(e["signal"] == "SERVICE_UNAVAILABLE" and e["value"] == 0 for e in incident["evidence"]),
                   "unavailability evidence identifies the stopped user service")
        self.compose("start", "user-service")
        self.wait(lambda: self.healthy(["user-service"]), "user service healthy after restart")
        self.resolved(incident)
        self.clear()
        self.user = self.http("user-service", "/api/users", {"name": "Recovered", "email": self.run_id + "-recovered@example.test"}, 201)["id"]

    def errors(self):
        # Configured failure rate alone returns 422, excluded by the 5xx rule.
        # Combine rate=1 with delay beyond the existing 1500ms order timeout.
        self.payment(rate=1, latency=2200)
        correlation, _ = self.order(504, label="error-warm")
        self.event("PaymentFailed", correlation)
        def drive():
            self.order(504, label="error")
            return self.find("HIGH_ERROR_RATE", "order-service")
        incident = self.wait(drive, "F: enough real 504 responses trigger HIGH_ERROR_RATE")
        self.check(any(e["value"] > e["threshold"] >= .2 for e in incident["evidence"]),
                   "error evidence exceeds unchanged HTTP 5xx fraction threshold")
        self.payment()
        self.order()
        self.resolved(incident)
        self.clear()

    def run(self, build):
        try:
            active = self.compose("ps", "--status", "running", "--quiet").stdout.strip()
            if active:
                raise RuntimeError("Existing Compose containers are running; stop them before this owned-stack verification")
            for port in [*PORTS.values(), 9090, 9092]:
                with socket.socket() as sock:
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        raise RuntimeError(f"Port {port} already occupied; no services were changed")
            with tempfile.TemporaryDirectory(prefix="step10-compose-") as temp:
                self.override = Path(temp) / "verification.json"
                self.compose("config", "--quiet")
                self.check(True, "full-stack Compose configuration valid")
                if build:
                    self.compose("build", timeout=1800)
                    self.check(True, "all eight application images built")
                self.owned = True
                try:
                    self.compose("up", "-d")
                    self.wait(lambda: self.healthy([*PORTS, "kafka", "prometheus"]), "all ten long-running containers healthy", 300)
                    self.scenario("A Normal traffic", self.normal)
                    failures = []
                    for name, action in [("B Payment end-to-end", self.payment_failure),
                                         ("H Recurrence", self.recurrence), ("C Inventory failure", self.inventory),
                                         ("D High latency", self.latency), ("E Service unavailable", self.unavailable),
                                         ("F High error rate", self.errors)]:
                        try:
                            self.scenario(name, action)
                        except Exception as error:
                            failures.append(f"{name}: {error}")
                            self.report["scenario_errors"] = failures
                            print("FAIL:", failures[-1], flush=True)
                            try:
                                self.diagnostics(name)
                            except Exception as diagnostic_error:
                                self.report["diagnostic_error"] = type(diagnostic_error).__name__
                            # Continue independent scenarios only after restoring a healthy baseline.
                            self.payment()
                            self.compose("start", "user-service")
                            self.clear()
                    if failures:
                        raise AssertionError("; ".join(failures))
                    self.report["status"] = "PASS"
                finally:
                    # Capture only API data, never expanded config/environment or raw secrets.
                    try:
                        self.report["final_incidents"] = self.incidents()
                        self.report["targets"] = self.query('up{job=~"simulated-services.*"}')
                    except Exception as error:
                        self.report["diagnostic_error"] = type(error).__name__
                    result = self.compose("down", required=False)
                    self.report["cleanup"] = "PASS" if result.returncode == 0 else "FAILED"
                    if result.returncode:
                        raise RuntimeError("Compose cleanup failed; inspect owned stack")
        except Exception as error:
            self.report["status"] = "FAILED"
            self.report["error"] = str(error)
            raise
        finally:
            self.report["finished_at"] = datetime.now(timezone.utc).isoformat()
            self.report["passed_checks"] = len(self.report["checks"])
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text(json.dumps(self.report, indent=2), encoding="utf-8")
            print(f"{self.report['status']}: {len(self.report['checks'])} checks; report {self.report_path}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="build all eight images before starting")
    parser.add_argument("--report", type=Path, default=ROOT / ".verification/step10.json")
    parser.add_argument("--frontend-port", type=int, default=5173,
                        help="temporary dashboard host port; requires Compose supporting !override")
    args = parser.parse_args()
    Suite(args.report, args.frontend_port).run(args.build)


if __name__ == "__main__":
    main()
