package com.aiincidentinvestigator.simulation.payment;

import java.math.BigDecimal;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("simulation")
public record SimulationProperties(
        @Min(0) @Max(60000) long latencyMs,
        @NotNull @DecimalMin("0") @DecimalMax("1") BigDecimal failureRate,
        boolean forceFailure) {}
