package com.aiincidentinvestigator.incidents;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.jdbc.core.JdbcTemplate;
import static com.aiincidentinvestigator.incidents.Fixtures.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class ReliabilityMetricsTest {
    @Test @SuppressWarnings("unchecked")
    void countsDeduplicationWithBoundedLabelsAndMarksUnavailableGauges() {
        var registry = new SimpleMeterRegistry();
        ObjectProvider<JdbcTemplate> provider = mock(ObjectProvider.class);
        var metrics = new ReliabilityMetrics(registry, provider);
        var window = new BusinessEventWindow(config(), CLOCK);
        window.setReliabilityMetrics(metrics);
        var event = event("PaymentFailed", "payment-service", "unique-request");
        window.accept(event); window.accept(event);
        assertThat(registry.get("investigator.events").tag("outcome", "accepted").counter().count()).isEqualTo(1);
        assertThat(registry.get("investigator.events").tag("outcome", "duplicate").counter().count()).isEqualTo(1);
        assertThat(registry.get("investigator.outbox.pending").gauge().value()).isZero();
        var jdbc = mock(JdbcTemplate.class);
        when(provider.getIfAvailable()).thenReturn(jdbc);
        when(jdbc.queryForObject(anyString(), eq(Double.class))).thenThrow(new IllegalStateException("offline"));
        assertThat(registry.get("investigator.outbox.pending").gauge().value()).isNaN();
        assertThat(registry.getMeters()).allSatisfy(meter ->
                assertThat(meter.getId().getTags()).allSatisfy(tag -> assertThat(tag.getKey()).isEqualTo("outcome")));
    }
}
