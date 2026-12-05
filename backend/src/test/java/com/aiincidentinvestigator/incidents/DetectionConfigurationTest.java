package com.aiincidentinvestigator.incidents;

import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class DetectionConfigurationTest {
    @Test void shutdownDrainsQueuedEvents() throws Exception {
        var executor = new DetectionConfiguration().incidentEventExecutor();
        executor.initialize();
        var started = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var finished = new CountDownLatch(1);
        var shutdown = Executors.newSingleThreadExecutor();
        try {
            executor.execute(() -> {
                started.countDown();
                try { release.await(); }
                catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            });
            assertTrue(started.await(5, TimeUnit.SECONDS));
            executor.execute(finished::countDown);
            var stopped = shutdown.submit(executor::shutdown);
            // Shutdown closes submission before the blocked task is released.
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
            while (!executor.getThreadPoolExecutor().isShutdown() && System.nanoTime() < deadline) Thread.onSpinWait();
            assertTrue(executor.getThreadPoolExecutor().isShutdown());
            release.countDown();
            stopped.get(5, TimeUnit.SECONDS);
            assertEquals(0, finished.getCount());
        } finally {
            release.countDown();
            executor.shutdown();
            shutdown.shutdownNow();
        }
    }
}
