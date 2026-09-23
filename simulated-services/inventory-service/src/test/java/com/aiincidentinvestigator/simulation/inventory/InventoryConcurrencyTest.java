package com.aiincidentinvestigator.simulation.inventory;

import java.util.ArrayList;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.Test;
import com.aiincidentinvestigator.simulation.inventory.web.ApiException;
import static org.assertj.core.api.Assertions.*;

class InventoryConcurrencyTest {
    @Test
    void concurrentReservationsCannotOversell() throws Exception {
        var store = new InventoryStore(new InventoryProperties(5), org.mockito.Mockito.mock(com.aiincidentinvestigator.simulation.inventory.events.EventPublisher.class), new InventoryMetrics(new io.micrometer.core.instrument.simple.SimpleMeterRegistry()));
        var attempts = new ArrayList<Callable<Boolean>>();
        for (int i = 0; i < 20; i++) {
            attempts.add(() -> {
                try {
                    store.reserve("SKU-001", new InventoryController.ReserveRequest(UUID.randomUUID(), 1));
                    return true;
                } catch (ApiException exception) {
                    assertThat(exception.code()).isEqualTo("INSUFFICIENT_INVENTORY");
                    return false;
                }
            });
        }
        try (var executor = Executors.newFixedThreadPool(8)) {
            int successes = 0;
            for (var result : executor.invokeAll(attempts)) if (result.get()) successes++;
            assertThat(successes).isEqualTo(5);
        }
        assertThat(store.get("SKU-001").availableQuantity()).isZero();
    }

    @Test
    void reservationCannotBeReusedForDifferentQuantityOrAfterRelease() {
        var store = new InventoryStore(new InventoryProperties(5), org.mockito.Mockito.mock(com.aiincidentinvestigator.simulation.inventory.events.EventPublisher.class), new InventoryMetrics(new io.micrometer.core.instrument.simple.SimpleMeterRegistry()));
        UUID id = UUID.randomUUID();
        store.reserve("SKU-001", new InventoryController.ReserveRequest(id, 1));
        assertThatThrownBy(() -> store.reserve("SKU-001", new InventoryController.ReserveRequest(id, 2)))
                .isInstanceOf(ApiException.class);
        store.release("SKU-001", id);
        assertThatThrownBy(() -> store.reserve("SKU-001", new InventoryController.ReserveRequest(id, 1)))
                .isInstanceOf(ApiException.class);
        assertThat(store.get("SKU-001").availableQuantity()).isEqualTo(5);
    }
}
