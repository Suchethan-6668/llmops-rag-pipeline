package com.llmops.instrumentation.openinference;

import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationHandler;
import io.micrometer.tracing.Span;
import io.micrometer.tracing.handler.TracingObservationHandler;
import org.springframework.ai.chat.model.ChatResponse;
import org.springframework.ai.chat.observation.ChatModelObservationContext;
import org.springframework.ai.chat.prompt.Prompt;
import org.springframework.stereotype.Component;

/** Maps Spring AI chat observations to OpenInference LLM attributes for Phoenix. */
@Component
public class OpenInferenceChatSpanEnricher implements ObservationHandler<ChatModelObservationContext> {

    @Override
    public void onStop(ChatModelObservationContext context) {
        Span span = span(context);
        if (span == null) {
            return;
        }
        Prompt request = context.getRequest();
        ChatResponse response = context.getResponse();
        var inputMessages = request.getInstructions();
        var outputTexts = response == null ? java.util.List.<String>of() : OpenInferenceAttributes.generationTexts(response.getResults());
        String outputValue = String.join("\n", outputTexts);
        OpenInferenceAttributes.tagLlm(
                span,
                inputMessages,
                outputTexts,
                OpenInferenceAttributes.messagesText(inputMessages),
                outputValue);
    }

    @Override
    public boolean supportsContext(Observation.Context context) {
        return context instanceof ChatModelObservationContext;
    }

    private static Span span(ChatModelObservationContext context) {
        TracingObservationHandler.TracingContext tracingContext =
                context.get(TracingObservationHandler.TracingContext.class);
        return tracingContext == null ? null : tracingContext.getSpan();
    }
}
