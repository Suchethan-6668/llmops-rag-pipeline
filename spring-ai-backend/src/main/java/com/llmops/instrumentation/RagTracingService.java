package com.llmops.instrumentation;

import com.llmops.service.rag.types.RagTypes.ValidationResult;
import io.micrometer.tracing.Span;
import io.micrometer.tracing.Tracer;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Supplier;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** OpenTelemetry spans for RAG pipeline steps (Phoenix-compatible OTLP export). */
@Service
@Slf4j
public class RagTracingService {

    private final Tracer tracer;
    private final com.llmops.config.AppProperties props;
    private final boolean tracingExportEnabled;

    public RagTracingService(
            @Autowired(required = false) Tracer tracer,
            com.llmops.config.AppProperties props,
            @Value("${management.tracing.enabled:true}") boolean tracingExportEnabled) {
        this.tracer = tracer;
        this.props = props;
        this.tracingExportEnabled = tracingExportEnabled;
    }

    public <T> T trace(String spanName, Supplier<T> action) {
        if (tracer == null) {
            return action.get();
        }
        Span span = tracer.nextSpan().name(spanName).start();
        try (Tracer.SpanInScope ignored = tracer.withSpan(span)) {
            return action.get();
        } catch (RuntimeException ex) {
            span.error(ex);
            throw ex;
        } finally {
            span.end();
        }
    }

    /** Top-level RAG query span with OpenInference input/output for Phoenix LLM traces. */
    public <T> T traceRagQuery(
            String question,
            String userId,
            String threadId,
            Supplier<T> action,
            java.util.function.Function<T, String> answerExtractor) {
        if (tracer == null) {
            return action.get();
        }
        Span span = tracer.nextSpan().name("rag.query").start();
        try (Tracer.SpanInScope ignored = tracer.withSpan(span)) {
            tag(span, "openinference.span.kind", "CHAIN");
            tag(span, "input.value", truncate(question));
            if (userId != null) {
                tag(span, "user.id", userId);
                tag(span, "user_id", userId);
            }
            if (threadId != null) {
                tag(span, "session.id", threadId);
                tag(span, "thread_id", threadId);
            }
            T result = action.get();
            tag(span, "output.value", truncate(answerExtractor.apply(result)));
            return result;
        } catch (RuntimeException ex) {
            span.error(ex);
            throw ex;
        } finally {
            span.end();
        }
    }

    private static void tag(Span span, String key, String value) {
        if (value != null && !value.isBlank()) {
            span.tag(key, value);
        }
    }

    private static String truncate(String value) {
        if (value == null) {
            return "";
        }
        int max = 8000;
        return value.length() <= max ? value : value.substring(0, max) + "…";
    }

    public void setMessageAttributes(String userId, String threadId) {
        if (tracer == null) {
            return;
        }
        Span span = tracer.currentSpan();
        if (span == null) {
            return;
        }
        if (userId != null) {
            span.tag("user.id", userId);
            span.tag("user_id", userId);
        }
        if (threadId != null) {
            span.tag("session.id", threadId);
            span.tag("thread_id", threadId);
        }
    }

    public void recordValidationSpan(ValidationResult validation) {
        if (tracer == null || validation == null) {
            return;
        }
        Span span = tracer.currentSpan();
        if (span == null) {
            return;
        }
        span.tag("openinference.span.kind", "EVALUATOR");
        span.tag("rag.validation.passed", String.valueOf(validation.passed()));
        span.tag("rag.validation.faithfulness", String.valueOf(validation.faithfulnessScore()));
        span.tag("rag.validation.relevance", String.valueOf(validation.relevanceScore()));
        span.tag("rag.validation.method", validation.method());
    }

    public Map<String, Object> tracingStatus() {
        Map<String, Object> status = new LinkedHashMap<>();
        boolean uiReachable = isPortOpen(props.phoenixUiUrl());
        boolean tracingActive = tracingExportEnabled && tracer != null && uiReachable;
        status.put("enabled", tracingActive);
        status.put("ui_reachable", uiReachable);
        status.put("ui_url", props.phoenixUiUrl());
        status.put(
                "collector_endpoint",
                props.phoenixCollectorEndpoint().replaceAll("/$", "") + "/v1/traces");
        status.put("project", tracingActive ? props.phoenixProjectName() : null);
        return status;
    }

    private boolean isPortOpen(String url) {
        try {
            String host = "localhost";
            int port = 6006;
            if (url != null && url.contains("://")) {
                var uri = java.net.URI.create(url);
                if (uri.getHost() != null) {
                    host = uri.getHost();
                }
                if (uri.getPort() > 0) {
                    port = uri.getPort();
                }
            }
            if ("0.0.0.0".equals(host) || "::".equals(host)) {
                host = "127.0.0.1";
            }
            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(host, port), 750);
                return true;
            }
        } catch (Exception ex) {
            return false;
        }
    }
}
