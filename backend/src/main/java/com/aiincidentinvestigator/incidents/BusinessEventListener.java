package com.aiincidentinvestigator.incidents;

import java.time.Duration;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.kafka.clients.consumer.*;
import org.slf4j.LoggerFactory;
import org.springframework.context.event.EventListener;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.event.ListenerContainerIdleEvent;
import org.springframework.stereotype.Component;

@Component
public class BusinessEventListener {
    private ReliabilityMetrics metrics;
    @org.springframework.beans.factory.annotation.Autowired
    public void setReliabilityMetrics(ReliabilityMetrics metrics) { this.metrics = metrics; }
    private final ObjectMapper mapper;
    private final BusinessEventWindow window;
    public BusinessEventListener(ObjectMapper mapper, BusinessEventWindow window) {
        this.mapper = mapper; this.window = window;
    }
    @KafkaListener(id = "incident-detector", groupId = "${spring.kafka.consumer.group-id}", topics = "${events.topic}",
            autoStartup = "${incident-detection.enabled}", batch = "true")
    public void receiveBatch(java.util.List<ConsumerRecord<String, String>> records, Consumer<String, String> consumer) {
        for (int i = 0; i < records.size(); i++) {
            try { receive(records.get(i)); }
            catch (RuntimeException error) {
                throw new org.springframework.kafka.listener.BatchListenerFailedException(
                        "Event processing failed", error, i);
            }
        }
        confirmProgress(consumer);
    }
    public void receive(ConsumerRecord<String, String> record) {
        try {
            DomainEvent event = decode(record.value());
            EventEnvelopeValidator.validateKey(event, record.key());
            window.accept(event, record.topic(), record.partition(), record.offset());
        } catch (InvalidEventException error) {
            if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.REJECTED);
            LoggerFactory.getLogger(getClass()).atWarn().addKeyValue("operation", "EVENT_REJECTED")
                    .addKeyValue("topic", record.topic()).addKeyValue("partition", record.partition())
                    .addKeyValue("offset", record.offset()).setCause(error).log("Invalid business event rejected");
            window.unavailable();
            throw error;
        } catch (RuntimeException error) {
            if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.PROCESSING_FAILED);
            window.unavailable();
            throw error;
        }
    }
    private DomainEvent decode(String payload) {
        if (payload == null) throw new InvalidEventException("Null event payload");
        try {
            return mapper.readValue(payload, DomainEvent.class);
        } catch (JsonProcessingException error) {
            throw new InvalidEventException("Malformed event payload", error);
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
            String topic = assigned.iterator().next().topic();
            // Local caught-up state cannot prove global progress when another
            // detector owns some partitions. Fail closed for automatic resolution.
            var partitions = consumer.partitionsFor(topic);
            if (partitions == null || partitions.size() != assigned.size()) { window.unavailable(); return; }
            var ends = consumer.endOffsets(assigned, Duration.ofSeconds(2));
            for (var partition : assigned) {
                if (consumer.position(partition) < ends.get(partition)) { window.unavailable(); return; }
            }
            window.caughtUp();
        } catch (RuntimeException error) { window.unavailable(); }
    }
}
