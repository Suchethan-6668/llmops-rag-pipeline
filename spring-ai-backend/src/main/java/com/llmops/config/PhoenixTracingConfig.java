package com.llmops.config;

import io.micrometer.observation.ObservationPredicate;
import io.opentelemetry.exporter.otlp.http.trace.OtlpHttpSpanExporterBuilder;
import org.springframework.boot.actuate.autoconfigure.tracing.ConditionalOnEnabledTracing;
import org.springframework.boot.actuate.autoconfigure.tracing.otlp.OtlpHttpSpanExporterBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.server.observation.ServerRequestObservationContext;

/**
 * Phoenix/OpenInference OTLP wiring: project routing + skip noisy HTTP/security spans.
 */
@Configuration
@ConditionalOnEnabledTracing
public class PhoenixTracingConfig {

    @Bean
    OtlpHttpSpanExporterBuilderCustomizer phoenixProjectHeaderCustomizer(AppProperties props) {
        return (OtlpHttpSpanExporterBuilder builder) -> builder.addHeader(
                "x-project-name", props.phoenixProjectName());
    }

    /** Skip health polls, swagger, and any remaining Spring Security observations. */
    @Bean
    ObservationPredicate skipNoisyHttpAndSecurityObservations() {
        return (name, context) -> {
            if (name != null && name.startsWith("spring.security")) {
                return false;
            }
            if (!(context instanceof ServerRequestObservationContext serverContext)) {
                return true;
            }
            String path = serverContext.getCarrier().getRequestURI();
            if (path == null) {
                return true;
            }
            return !path.equals("/health")
                    && !path.startsWith("/actuator")
                    && !path.equals("/swagger-ui.html")
                    && !path.startsWith("/v3/api-docs")
                    && !path.equals("/")
                    && !"OPTIONS".equalsIgnoreCase(serverContext.getCarrier().getMethod());
        };
    }
}
