package com.aiincidentinvestigator.incidents;

import jakarta.validation.constraints.*;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("incident-detection")
public record DetectionProperties(
        boolean enabled,
        @Min(250) long evaluationIntervalMs,
        @Min(15) @Max(3600) long windowSeconds,
        @DecimalMin("0.0") @DecimalMax("1.0") double errorRateThreshold,
        @Min(1) int minimumRequests,
        @Min(1) long latencyThresholdMs,
        @Min(1) int paymentFailureThreshold,
        @Min(1) int inventoryFailureThreshold,
        @Min(1) int orderFailureThreshold,
        @Min(1) int downstreamFailureThreshold,
        @Min(1000) long unhealthyDurationMs,
        @Min(5000) long telemetryFreshnessMs,
        @NotBlank String prometheusUrl) {}
