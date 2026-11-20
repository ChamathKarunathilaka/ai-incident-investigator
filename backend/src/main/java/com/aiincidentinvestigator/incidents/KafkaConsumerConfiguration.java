package com.aiincidentinvestigator.incidents;

import java.time.Duration;
import org.apache.kafka.common.TopicPartition;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.util.backoff.FixedBackOff;

@Configuration
public class KafkaConsumerConfiguration {
    private ReliabilityMetrics metrics;
    @org.springframework.beans.factory.annotation.Autowired
    public void setReliabilityMetrics(ReliabilityMetrics metrics) { this.metrics = metrics; }
    @Bean org.springframework.kafka.config.ConcurrentKafkaListenerContainerFactory<Object, Object> kafkaListenerContainerFactory(
            org.springframework.boot.autoconfigure.kafka.ConcurrentKafkaListenerContainerFactoryConfigurer configurer,
            org.springframework.kafka.core.ConsumerFactory<Object, Object> consumerFactory,
            BusinessEventWindow window) {
        var factory = new org.springframework.kafka.config.ConcurrentKafkaListenerContainerFactory<Object, Object>();
        configurer.configure(factory, consumerFactory);
        factory.getContainerProperties().setConsumerRebalanceListener(
                new org.springframework.kafka.listener.ConsumerAwareRebalanceListener() {
                    @Override public void onPartitionsRevoked(java.util.Collection<TopicPartition> partitions) { window.unavailable(); }
                    @Override public void onPartitionsAssigned(java.util.Collection<TopicPartition> partitions) { window.unavailable(); }
                    @Override public void onPartitionsLost(java.util.Collection<TopicPartition> partitions) { window.unavailable(); }
                });
        return factory;
    }

    @Bean DefaultErrorHandler kafkaErrorHandler(KafkaTemplate<String, String> kafka,
            @Value("${events.dlt-topic:incident-events.detector-dlt}") String topic,
            @Value("${events.retry-delay-ms:1000}") long delay,
            @Value("${events.retry-attempts:2}") long retries) {
        var recoverer = new DeadLetterPublishingRecoverer(kafka,
                (record, error) -> new TopicPartition(topic, record.partition()));
        recoverer.setFailIfSendResultIsError(true);
        recoverer.setWaitForSendResultTimeout(Duration.ofSeconds(10));
        var handler = new DefaultErrorHandler(recoverer, new FixedBackOff(delay, retries));
        handler.addNotRetryableExceptions(InvalidEventException.class);
        handler.setRetryListeners(new org.springframework.kafka.listener.RetryListener() {
            @Override public void failedDelivery(org.apache.kafka.clients.consumer.ConsumerRecord<?, ?> record,
                    Exception error, int attempt) { }
            @Override public void recovered(org.apache.kafka.clients.consumer.ConsumerRecord<?, ?> record, Exception error) {
                if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.RECOVERED);
            }
            @Override public void recoveryFailed(org.apache.kafka.clients.consumer.ConsumerRecord<?, ?> record,
                    Exception original, Exception failure) {
                if (metrics != null) metrics.record(ReliabilityMetrics.Outcome.RECOVERY_FAILED);
            }
        });
        return handler;
    }
}
