package com.llmops.instrumentation.openinference;

import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationHandler;
import io.micrometer.tracing.Span;
import io.micrometer.tracing.handler.TracingObservationHandler;
import java.util.List;
import org.springframework.ai.document.Document;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.observation.VectorStoreObservationContext;
import org.springframework.stereotype.Component;
import org.springframework.util.CollectionUtils;

/** Maps Spring AI vector-store query observations to OpenInference RETRIEVER attributes. */
@Component
public class OpenInferenceVectorStoreSpanEnricher implements ObservationHandler<VectorStoreObservationContext> {

    @Override
    public void onStop(VectorStoreObservationContext context) {
        if (!VectorStoreObservationContext.Operation.QUERY.value().equals(context.getOperationName())) {
            return;
        }
        Span span = span(context);
        if (span == null) {
            return;
        }
        SearchRequest queryRequest = context.getQueryRequest();
        String query = queryRequest == null ? "" : queryRequest.getQuery();
        List<String> docs = CollectionUtils.isEmpty(context.getQueryResponse())
                ? List.of()
                : context.getQueryResponse().stream().map(Document::getText).toList();
        OpenInferenceAttributes.tagRetriever(span, query, docs);
    }

    @Override
    public boolean supportsContext(Observation.Context context) {
        return context instanceof VectorStoreObservationContext;
    }

    private static Span span(VectorStoreObservationContext context) {
        TracingObservationHandler.TracingContext tracingContext =
                context.get(TracingObservationHandler.TracingContext.class);
        return tracingContext == null ? null : tracingContext.getSpan();
    }
}
