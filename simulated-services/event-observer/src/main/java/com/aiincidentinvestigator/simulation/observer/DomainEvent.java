package com.aiincidentinvestigator.simulation.observer;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import com.fasterxml.jackson.annotation.JsonFormat;
import jakarta.validation.constraints.*;

public record DomainEvent(@Min(1) @Max(1) int schemaVersion, @NotNull UUID eventId,
        @NotBlank String eventType, @NotNull @JsonFormat(shape = JsonFormat.Shape.STRING) Instant timestamp,
        @NotBlank @Pattern(regexp = "[A-Za-z0-9._:-]{1,128}") String correlationId, @NotBlank String serviceName,
        @NotBlank String entityId, @NotNull Map<String, Object> data) {}
