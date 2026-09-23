package com.aiincidentinvestigator.incidents;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.anything;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

class PrometheusTelemetryTest {
    RestClient.Builder builder = RestClient.builder().baseUrl("http://localhost:9090");
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    PrometheusTelemetry telemetry = new PrometheusTelemetry(config(),builder.build());
    String row(String labels, double value) {
        return "{\"metric\":{" + labels + "},\"value\":[0,\"" + value + "\"]}";
    }
    void response(String rows) {
        server.expect(anything()).andRespond(withSuccess(
                "{\"status\":\"success\",\"data\":{\"resultType\":\"vector\",\"result\":["+rows+"]}}",MediaType.APPLICATION_JSON));
    }
    @Test void mapsRequestsErrorsLatencyAndDownstreamOperations() {
        String service = "\"service\":\"order-service\"";
        response(row(service,1)); response(row(service,2)); response(row(service,10));
        response(row(service,3)); response(row(service,12));
        response(row(service+",\"operation\":\"PROCESS_PAYMENT\"",4)+","
                +row(service+",\"operation\":\"RESERVE_INVENTORY\"",2)+","
                +row(service+",\"operation\":\"RELEASE_INVENTORY\"",1));
        var samples = telemetry.read();
        var order = samples.stream().filter(s->s.service().equals("order-service")).findFirst().orElseThrow();
        assertThat(order.available()).isTrue();
        assertThat(order.requests()).isEqualTo(10);
        assertThat(order.errors()).isEqualTo(3);
        assertThat(order.durationSeconds()).isEqualTo(12);
        assertThat(order.downstreamFailures()).containsEntry("payment-service",4d).containsEntry("inventory-service",3d);
        assertThat(samples.stream().filter(s->s.service().equals("user-service")).findFirst().orElseThrow().available()).isNull();
        server.verify();
    }
    @Test void staleUpIsUnknownRatherThanRecovery() {
        response(row("\"service\":\"payment-service\"",1));
        response(row("\"service\":\"payment-service\"",16));
        for(int i=0;i<4;i++) response("");
        assertThat(telemetry.read()).allMatch(s->s.available()==null);
        server.verify();
    }
    @Test void failedPrometheusRequestIsNotInterpretedAsZeroFailures() {
        server.expect(anything()).andRespond(withServerError());
        assertThatThrownBy(()->telemetry.read()).isInstanceOf(RuntimeException.class);
        server.verify();
    }
}
