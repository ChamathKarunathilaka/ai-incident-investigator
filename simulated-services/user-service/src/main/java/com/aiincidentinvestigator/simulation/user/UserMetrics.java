package com.aiincidentinvestigator.simulation.user;

import java.util.Map;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

@Component
public class UserMetrics {
    private final Counter created;
    private final Map<String, Counter> requests;

    public UserMetrics(MeterRegistry registry) {
        created = registry.counter("simulation.users.creations");
        requests = Map.of("GET", registry.counter("simulation.users.requests", "method", "GET"),
                "POST", registry.counter("simulation.users.requests", "method", "POST"),
                "OTHER", registry.counter("simulation.users.requests", "method", "OTHER"));
    }

    public void created() { created.increment(); }
    public void requested(String method) { requests.getOrDefault(method, requests.get("OTHER")).increment(); }
}
