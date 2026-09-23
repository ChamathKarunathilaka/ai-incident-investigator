package com.aiincidentinvestigator.simulation.observer;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.util.backoff.FixedBackOff;

@Configuration
public class ConsumerConfiguration {
    private static final Logger log = LoggerFactory.getLogger(ConsumerConfiguration.class);

    @Bean
    public DefaultErrorHandler kafkaErrorHandler() {
        // Malformed records are logged and skipped, rather than blocking the partition forever.
        return new DefaultErrorHandler((record, exception) ->
                log.atError().addKeyValue("operation", "EVENT_REJECTED")
                        .addKeyValue("topic", record.topic()).addKeyValue("partition", record.partition())
                        .addKeyValue("offset", record.offset())
                        .addKeyValue("errorType", exception.getClass().getSimpleName())
                        .log("Invalid Kafka record skipped; inspect its topic/partition/offset"),
                new FixedBackOff(0, 0));
    }
}
