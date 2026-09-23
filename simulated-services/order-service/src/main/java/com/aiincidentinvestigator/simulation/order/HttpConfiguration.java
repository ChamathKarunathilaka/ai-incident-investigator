package com.aiincidentinvestigator.simulation.order;

import org.slf4j.MDC;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.RestClient;
import com.aiincidentinvestigator.simulation.order.web.CorrelationFilter;

@Configuration
public class HttpConfiguration {
    @Bean
    public RestClient downstreamClient(DownstreamProperties properties) {
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(properties.connectTimeoutMs());
        factory.setReadTimeout(properties.readTimeoutMs());
        return RestClient.builder().requestFactory(factory)
                .requestInterceptor((request, body, execution) -> {
                    String id = MDC.get("correlationId");
                    if (id != null) request.getHeaders().set(CorrelationFilter.HEADER, id);
                    return execution.execute(request, body);
                }).build();
    }
}
