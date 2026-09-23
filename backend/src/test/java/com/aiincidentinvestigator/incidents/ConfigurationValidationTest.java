package com.aiincidentinvestigator.incidents;
import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Configuration;
import static org.assertj.core.api.Assertions.*;
class ConfigurationValidationTest {
    @Configuration @EnableConfigurationProperties(DetectionProperties.class) static class Config {}
    @Test void rejectsInvalidThresholdAndWindow() {
        new ApplicationContextRunner().withUserConfiguration(Config.class)
            .withPropertyValues("incident-detection.enabled=true","incident-detection.evaluation-interval-ms=1000",
                "incident-detection.window-seconds=1","incident-detection.error-rate-threshold=2",
                "incident-detection.minimum-requests=5","incident-detection.latency-threshold-ms=1000",
                "incident-detection.payment-failure-threshold=3","incident-detection.inventory-failure-threshold=3",
                "incident-detection.order-failure-threshold=3","incident-detection.downstream-failure-threshold=3",
                "incident-detection.unhealthy-duration-ms=15000","incident-detection.telemetry-freshness-ms=15000",
                "incident-detection.prometheus-url=http://localhost:9090")
            .run(context -> assertThat(context).hasFailed());
    }
}
