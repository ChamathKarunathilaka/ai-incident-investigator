package com.aiincidentinvestigator.incidents;

import java.time.Clock;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.*;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

@Configuration
@EnableScheduling
@EnableConfigurationProperties(DetectionProperties.class)
public class DetectionConfiguration {
    @Bean Clock detectionClock() { return Clock.systemUTC(); }
    @Bean DetectionRules detectionRules(DetectionProperties properties) { return new DetectionRules(properties); }
    @Bean("incidentEventExecutor")
    ThreadPoolTaskExecutor incidentEventExecutor() {
        var executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(1);
        executor.setMaxPoolSize(1);
        executor.setQueueCapacity(100);
        executor.setThreadNamePrefix("incident-events-");
        executor.setWaitForTasksToCompleteOnShutdown(true);
        executor.setAwaitTerminationSeconds(10);
        return executor;
    }
}
