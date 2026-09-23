package com.aiincidentinvestigator.incidents;

import java.time.Duration;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.kafka.clients.consumer.*;
import org.slf4j.LoggerFactory;
import org.springframework.context.event.EventListener;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.event.ListenerContainerIdleEvent;
import org.springframework.stereotype.Component;

@Component
public class BusinessEventListener {
    private final ObjectMapper mapper;
    private final BusinessEventWindow window;
    public BusinessEventListener(ObjectMapper mapper, BusinessEventWindow window) {
        this.mapper = mapper; this.window = window;
    }
    @KafkaListener(id = "incident-detector", groupId = "${spring.kafka.consumer.group-id}", topics = "${events.topic}",
            autoStartup = "${incident-detection.enabled}", batch = "true")
    public void receiveBatch(java.util.List<ConsumerRecord<String, String>> records, Consumer<String, String> consumer) {
        records.forEach(this::receive);
        confirmProgress(consumer);
    }
    public void receive(ConsumerRecord<String, String> record) {
        try {
            var event = mapper.readValue(record.value(), DomainEvent.class);
            if (event.correlationId() == null || !event.correlationId().equals(record.key()))
                throw new IllegalArgumentException("Correlation key mismatch");
            window.accept(event);
        } catch (Exception error) {
            LoggerFactory.getLogger(getClass()).atWarn().addKeyValue("partition", record.partition())
                    .addKeyValue("offset", record.offset()).setCause(error).log("Invalid business event skipped");
        }
    }
    @EventListener
    public void idle(ListenerContainerIdleEvent event) {
        if (!event.getListenerId().startsWith("incident-detector")) return;
        // Runs on the consumer thread; only an acknowledged end-offset check can establish recovery.
        confirmProgress(event.getConsumer());
    }
    private void confirmProgress(Consumer<?, ?> consumer) {
        try {
            var assigned = consumer.assignment();
            if (assigned.isEmpty()) { window.unavailable(); return; }
            var ends = consumer.endOffsets(assigned, Duration.ofSeconds(2));
            for (var partition : assigned) {
                if (consumer.position(partition) < ends.get(partition)) { window.unavailable(); return; }
            }
            window.caughtUp();
        } catch (RuntimeException error) { window.unavailable(); }
    }
}
