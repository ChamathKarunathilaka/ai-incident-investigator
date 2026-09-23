package com.aiincidentinvestigator.simulation.order;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("downstream")
public record DownstreamProperties(
        @NotBlank @Pattern(regexp = "https?://[^\\s]+") String inventoryUrl,
        @NotBlank @Pattern(regexp = "https?://[^\\s]+") String paymentUrl,
        @Min(1) @Max(60000) int connectTimeoutMs,
        @Min(1) @Max(60000) int readTimeoutMs) {}
