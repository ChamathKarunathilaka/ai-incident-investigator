package com.aiincidentinvestigator.health;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.jdbc.core.JdbcTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

class ReadinessControllerTest {
    @SuppressWarnings("unchecked")
    private ObjectProvider<JdbcTemplate> provider = mock(ObjectProvider.class);

    @Test void memoryModeNeedsNoDatabase() {
        var response = new ReadinessController(provider).ready();
        assertThat(response.getStatusCode().value()).isEqualTo(200);
        assertThat(response.getBody().storage()).isEqualTo("memory");
    }

    @Test void databaseFailureReturnsUnavailableAndRecoveryReturnsReady() {
        var jdbc = mock(JdbcTemplate.class);
        when(provider.getIfAvailable()).thenReturn(jdbc);
        doThrow(new DataAccessResourceFailureException("private connection detail"))
                .doNothing().when(jdbc).execute(anyString());
        var controller = new ReadinessController(provider);
        var failed = controller.ready();
        assertThat(failed.getStatusCode().value()).isEqualTo(503);
        assertThat(failed.getBody().status()).isEqualTo("DOWN");
        assertThat(controller.ready().getStatusCode().value()).isEqualTo(200);
    }
}
