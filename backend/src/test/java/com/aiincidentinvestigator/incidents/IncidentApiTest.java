package com.aiincidentinvestigator.incidents;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import static com.aiincidentinvestigator.incidents.Incident.*;
import static com.aiincidentinvestigator.incidents.Fixtures.*;

@SpringBootTest(properties={"incident-detection.enabled=false", "incident-detection.latency-threshold-ms=1234"})
@AutoConfigureMockMvc
class IncidentApiTest {
    @Autowired MockMvc mvc;
    @Autowired IncidentStore store;
    @Autowired DetectionProperties properties;
    @Autowired org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler scheduler;
    @Test void configurationBindsDefaultsAndOverrides() {
        assertThat(scheduler.getScheduledThreadPoolExecutor().getCorePoolSize()).isEqualTo(2);
        assertThat(properties.enabled()).isFalse();
        assertThat(properties.latencyThresholdMs()).isEqualTo(1234);
        assertThat(properties.paymentFailureThreshold()).isEqualTo(3);
        assertThat(properties.windowSeconds()).isEqualTo(60);
    }
    @Test void incidentRoutesReturnEvidenceAndAppropriateStatus() throws Exception {
        UUID id = UUID.randomUUID();
        var key = new Key(Type.PAYMENT_FAILURE,"payment-service",null);
        var incident = new Incident(id,NOW,NOW,null,Type.PAYMENT_FAILURE,Severity.HIGH,"payment-service",null,
                "Payment failures","Test",Status.OPEN,List.of(new Evidence(NOW,"PaymentFailed",3,3,60,"test",UUID.randomUUID(),"corr")),
                "corr",Source.KAFKA);
        store.create(key,incident);
        mvc.perform(get("/api/health")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("UP"));
        mvc.perform(get("/api/incidents")).andExpect(status().isOk()).andExpect(jsonPath("$[0].incidentId").value(id.toString()));
        mvc.perform(get("/api/incidents/active")).andExpect(status().isOk()).andExpect(jsonPath("$[0].status").value("OPEN"));
        mvc.perform(get("/api/incidents/"+id)).andExpect(status().isOk()).andExpect(jsonPath("$.correlationId").value("corr"));
        mvc.perform(get("/api/incidents/"+id+"/evidence")).andExpect(status().isOk()).andExpect(jsonPath("$[0].value").value(3));
        mvc.perform(get("/api/incidents/"+id+"/history")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].changeType").value("CREATED"))
                .andExpect(jsonPath("$[0].revision").value(0));
        mvc.perform(get("/api/incidents/"+UUID.randomUUID())).andExpect(status().isNotFound());
        mvc.perform(get("/api/incidents/not-a-uuid")).andExpect(status().isBadRequest());
        store.resolve(id,NOW);
        mvc.perform(get("/api/incidents/active")).andExpect(status().isOk()).andExpect(content().json("[]"));
        mvc.perform(get("/api/incidents/"+id+"/history")).andExpect(status().isOk())
                .andExpect(jsonPath("$[1].changeType").value("RESOLVED"))
                .andExpect(jsonPath("$[1].revision").value(1));
    }
}
