"""Tool: get_service_metrics.

Queries the real Prometheus instance with the same PromQL
backend's PrometheusTelemetry.java uses (up, HTTP request/error/duration
counters excluding /actuator/*, and simulation_orders_downstream_failures_total),
so the investigation agent's telemetry evidence is measured, not invented.

This is a live snapshot taken *at investigation time*, which is not
necessarily the same window the backend used when it first detected the
incident - the evidence collector labels it accordingly (see evidence.py and
docs/ai-investigation.md). If Prometheus cannot be reached, callers must
treat metrics as missing evidence, not assume a healthy system.
"""
from __future__ import annotations

import httpx

SERVICES = ["user-service", "order-service", "payment-service", "inventory-service"]


class PrometheusUnavailableError(Exception):
    pass


class PrometheusClient:
    def __init__(self, base_url: str, timeout_seconds: float):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def _query(self, expr: str) -> list[dict]:
        try:
            response = httpx.get(
                f"{self._base_url}/api/v1/query", params={"query": expr}, timeout=self._timeout
            )
        except httpx.HTTPError as error:
            raise PrometheusUnavailableError(f"Prometheus unreachable: {error}") from error
        if response.status_code != 200:
            raise PrometheusUnavailableError(f"Prometheus returned {response.status_code}")
        payload = response.json()
        if payload.get("status") != "success":
            raise PrometheusUnavailableError("Prometheus query did not succeed")
        return payload["data"]["result"]

    def _values(self, expr: str, label: str = "service") -> dict[str, float]:
        result: dict[str, float] = {}
        for row in self._query(expr):
            try:
                result[row["metric"].get(label, "")] = float(row["value"][1])
            except (KeyError, ValueError, IndexError):
                continue
        return result

    def get_service_metrics(self, window_seconds: int) -> dict[str, dict]:
        """Tool: get_service_metrics. Returns, per service: available (bool
        or None if unscraped), request_count, error_rate, latency_ms; plus
        order-service's downstream_payment_failure_count/
        downstream_inventory_failure_count. Raises PrometheusUnavailableError
        if Prometheus cannot be reached at all."""
        window = f"{window_seconds}s"
        scope = '{job="simulated-services"}'
        http_scope = '{job="simulated-services",uri!~"/actuator.*"}'
        up = self._values(f"up{scope}")
        count = self._values(f"sum by(service)(increase(http_server_requests_seconds_count{http_scope}[{window}]))")
        errors = self._values(
            f'sum by(service)(increase(http_server_requests_seconds_count'
            f'{{job="simulated-services",uri!~"/actuator.*",status=~"5.."}}[{window}]))'
        )
        duration = self._values(f"sum by(service)(increase(http_server_requests_seconds_sum{http_scope}[{window}]))")
        downstream_rows = self._query(
            f'sum by(service,operation)(increase(simulation_orders_downstream_failures_total{scope}[{window}]))'
        )
        downstream = {"payment-service": 0.0, "inventory-service": 0.0}
        for row in downstream_rows:
            if row.get("metric", {}).get("service") != "order-service":
                continue
            operation = row["metric"].get("operation", "")
            dependency = {"PROCESS_PAYMENT": "payment-service", "RESERVE_INVENTORY": "inventory-service",
                          "RELEASE_INVENTORY": "inventory-service"}.get(operation)
            if dependency:
                try:
                    downstream[dependency] += float(row["value"][1])
                except (KeyError, ValueError, IndexError):
                    pass

        metrics: dict[str, dict] = {}
        for service in SERVICES:
            requests = count.get(service, 0.0)
            metrics[service] = {
                "available": (up[service] == 1) if service in up else None,
                "request_count": requests,
                "error_rate": (errors.get(service, 0.0) / requests) if requests > 0 else 0.0,
                "latency_ms": (duration.get(service, 0.0) * 1000 / requests) if requests > 0 else 0.0,
            }
        metrics["order-service"]["downstream_payment_failure_count"] = downstream["payment-service"]
        metrics["order-service"]["downstream_inventory_failure_count"] = downstream["inventory-service"]
        return metrics


def metrics_to_ml_features(metrics: dict[str, dict]) -> dict[str, float]:
    """Maps get_service_metrics() output onto app.ml.schema's numeric feature
    names. Availability defaults to 1 (matches app.ml.schema.NUMERIC_DEFAULTS)
    when Prometheus reported no sample for that service."""
    prefix = {"user-service": "user", "order-service": "order",
              "payment-service": "payment", "inventory-service": "inventory"}
    features: dict[str, float] = {}
    for service, short in prefix.items():
        row = metrics.get(service, {})
        available = row.get("available")
        features[f"{short}_available"] = 1.0 if available in (None, True) else 0.0
        features[f"{short}_request_count"] = float(row.get("request_count", 0.0))
        features[f"{short}_error_rate"] = float(row.get("error_rate", 0.0))
        features[f"{short}_latency_ms"] = float(row.get("latency_ms", 0.0))
    order_row = metrics.get("order-service", {})
    features["downstream_payment_failure_count"] = float(order_row.get("downstream_payment_failure_count", 0.0))
    features["downstream_inventory_failure_count"] = float(order_row.get("downstream_inventory_failure_count", 0.0))
    return features
