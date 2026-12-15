package com.sysops.ticketing.common;

import io.micrometer.observation.ObservationPredicate;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.server.observation.ServerRequestObservationContext;

/**
 * Keeps infrastructure probes out of the telemetry: Kubernetes hits the actuator health
 * endpoints constantly and Prometheus scrapes /actuator/prometheus every few seconds. At
 * a 1.0 sampling rate those would swamp the trace store, so requests under /actuator
 * produce neither a span nor an http.server.requests observation.
 */
@Configuration
public class ObservabilityConfig {

    @Bean
    public ObservationPredicate noActuatorObservations() {
        return (name, context) -> {
            if (context instanceof ServerRequestObservationContext serverContext) {
                String uri = serverContext.getCarrier().getRequestURI();
                return uri == null || !uri.startsWith("/actuator");
            }
            return true;
        };
    }
}
