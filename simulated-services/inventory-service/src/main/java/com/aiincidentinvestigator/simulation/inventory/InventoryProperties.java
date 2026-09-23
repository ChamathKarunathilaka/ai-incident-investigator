package com.aiincidentinvestigator.simulation.inventory;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("inventory")
public record InventoryProperties(@Min(0) @Max(1000000) int initialStock) {}
