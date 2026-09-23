package com.aiincidentinvestigator.incidents;

import java.time.Duration;
import java.util.*;
import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

@Component
public class PrometheusTelemetry {
    private final RestClient client;
    private final DetectionProperties config;
    @org.springframework.beans.factory.annotation.Autowired
    public PrometheusTelemetry(DetectionProperties config) {
        this.config = config;
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(2));
        factory.setReadTimeout(Duration.ofSeconds(3));
        client = RestClient.builder().baseUrl(config.prometheusUrl()).requestFactory(factory).build();
    }
    PrometheusTelemetry(DetectionProperties config, RestClient client) {
        this.config = config;
        this.client = client;
    }
    public List<DetectionRules.MetricSnapshot> read() {
        String scope = "{job=\"simulated-services\"}";
        String http = "{job=\"simulated-services\",uri!~\"/actuator.*\"}";
        String range = "[" + config.windowSeconds() + "s]";
        var up = values(query("up" + scope), "service");
        var age = values(query("time() - timestamp(up" + scope + ")"), "service");
        var count = values(query("sum by(service)(increase(http_server_requests_seconds_count" + http + range + "))"), "service");
        var errors = values(query("sum by(service)(increase(http_server_requests_seconds_count"
                + "{job=\"simulated-services\",uri!~\"/actuator.*\",status=~\"5..\"}" + range + "))"), "service");
        var duration = values(query("sum by(service)(increase(http_server_requests_seconds_sum" + http + range + "))"), "service");
        var downstream = query("sum by(service,operation)(increase(simulation_orders_downstream_failures_total"
                + scope + range + "))");
        var dependencies = new HashMap<String, Double>();
        for (JsonNode row : downstream) {
            if (!row.path("metric").path("service").asText().equals("order-service")) continue;
            String operation = row.path("metric").path("operation").asText();
            String dependency = switch (operation) {
                case "PROCESS_PAYMENT" -> "payment-service";
                case "RESERVE_INVENTORY", "RELEASE_INVENTORY" -> "inventory-service";
                default -> null;
            };
            if (dependency != null) dependencies.merge(dependency, number(row), Double::sum);
        }
        return DetectionRules.SERVICES.stream().map(service -> {
            Boolean available = up.containsKey(service) && age.getOrDefault(service, Double.MAX_VALUE) * 1000
                    <= config.telemetryFreshnessMs() ? up.get(service) == 1 : null;
            return new DetectionRules.MetricSnapshot(service, available, count.getOrDefault(service, 0d),
                    errors.getOrDefault(service, 0d), duration.getOrDefault(service, 0d),
                    service.equals("order-service") ? dependencies : Map.of());
        }).toList();
    }
    private JsonNode query(String expression) {
        JsonNode response = client.get().uri(builder -> builder.path("/api/v1/query")
                .queryParam("query", "{expression}").build(expression)).retrieve().body(JsonNode.class);
        if (response == null || !response.path("status").asText().equals("success")
                || !response.path("data").path("resultType").asText().equals("vector"))
            throw new IllegalStateException("Invalid Prometheus response");
        return response.path("data").path("result");
    }
    private Map<String, Double> values(JsonNode rows, String label) {
        var result = new HashMap<String, Double>();
        for (JsonNode row : rows) result.put(row.path("metric").path(label).asText(), number(row));
        return result;
    }
    private double number(JsonNode row) {
        double value = Double.parseDouble(row.path("value").path(1).asText());
        if (!Double.isFinite(value) || value < 0) throw new IllegalStateException("Invalid metric value");
        return value;
    }
}
