package com.llmops.instrumentation.openinference;

import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationHandler;
import io.micrometer.tracing.Span;
import io.micrometer.tracing.handler.TracingObservationHandler;
import org.springframework.ai.embedding.observation.EmbeddingModelObservationContext;
import org.springframework.stereotype.Component;

/** Maps Spring AI embedding observations to OpenInference EMBEDDING attributes for Phoenix. */
@Component
public class OpenInferenceEmbeddingSpanEnricher implements ObservationHandler<EmbeddingModelObservationContext> {

    @Override
    public void onStop(EmbeddingModelObservationContext context) {
        Span span = span(context);
        if (span == null) {
            return;
        }
        var inputs = context.getRequest().getInstructions();
        OpenInferenceAttributes.tagEmbedding(span, inputs);
    }

    @Override
    public boolean supportsContext(Observation.Context context) {
        return context instanceof EmbeddingModelObservationContext;
    }

    private static Span span(EmbeddingModelObservationContext context) {
        TracingObservationHandler.TracingContext tracingContext =
                context.get(TracingObservationHandler.TracingContext.class);
        return tracingContext == null ? null : tracingContext.getSpan();
    }
}
