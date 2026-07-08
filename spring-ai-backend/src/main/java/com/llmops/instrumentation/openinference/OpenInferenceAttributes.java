package com.llmops.instrumentation.openinference;

import io.micrometer.tracing.Span;
import java.util.List;
import org.springframework.ai.chat.messages.Message;
import org.springframework.ai.chat.model.Generation;
import org.springframework.util.CollectionUtils;
import org.springframework.util.StringUtils;

/** OpenInference semantic attributes for Phoenix Input/Output panels. */
final class OpenInferenceAttributes {

    static final int MAX_LEN = 8000;

    private OpenInferenceAttributes() {}

    static void tag(Span span, String key, String value) {
        if (span == null || !StringUtils.hasText(value)) {
            return;
        }
        span.tag(key, truncate(value));
    }

    static void tagLlm(
            Span span,
            List<Message> inputMessages,
            List<String> outputTexts,
            String inputValue,
            String outputValue) {
        tag(span, "openinference.span.kind", "LLM");
        tag(span, "llm.input_messages", messagesJson(inputMessages));
        tag(span, "llm.output_messages", outputTextsJson(outputTexts));
        tag(span, "input.value", inputValue);
        tag(span, "output.value", outputValue);
    }

    static void tagEmbedding(Span span, List<String> inputs) {
        tag(span, "openinference.span.kind", "EMBEDDING");
        String joined = String.join("\n", inputs);
        tag(span, "input.value", joined);
        tag(span, "embedding.text", joined);
    }

    static void tagRetriever(Span span, String query, List<String> documentTexts) {
        tag(span, "openinference.span.kind", "RETRIEVER");
        tag(span, "input.value", query);
        if (!CollectionUtils.isEmpty(documentTexts)) {
            tag(span, "output.value", String.join("\n---\n", documentTexts));
        }
    }

    static String messagesText(List<Message> messages) {
        if (CollectionUtils.isEmpty(messages)) {
            return "";
        }
        return messages.stream()
                .map(Message::getText)
                .filter(StringUtils::hasText)
                .reduce((a, b) -> a + "\n" + b)
                .orElse("");
    }

    static List<String> generationTexts(List<Generation> generations) {
        if (CollectionUtils.isEmpty(generations)) {
            return List.of();
        }
        return generations.stream()
                .map(g -> g.getOutput().getText())
                .filter(StringUtils::hasText)
                .toList();
    }

    private static String messagesJson(List<Message> messages) {
        if (CollectionUtils.isEmpty(messages)) {
            return "[]";
        }
        StringBuilder sb = new StringBuilder("[");
        boolean first = true;
        for (Message message : messages) {
            if (!first) {
                sb.append(',');
            }
            first = false;
            sb.append("{\"message.role\":\"")
                    .append(escapeJson(message.getMessageType().getValue()))
                    .append("\",\"message.content\":\"")
                    .append(escapeJson(message.getText()))
                    .append("\"}");
        }
        sb.append(']');
        return sb.toString();
    }

    private static String outputTextsJson(List<String> texts) {
        if (CollectionUtils.isEmpty(texts)) {
            return "[]";
        }
        StringBuilder sb = new StringBuilder("[");
        boolean first = true;
        for (String text : texts) {
            if (!first) {
                sb.append(',');
            }
            first = false;
            sb.append("{\"message.role\":\"assistant\",\"message.content\":\"")
                    .append(escapeJson(text))
                    .append("\"}");
        }
        sb.append(']');
        return sb.toString();
    }

    private static String escapeJson(String value) {
        if (value == null) {
            return "";
        }
        return value.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }

    private static String truncate(String value) {
        if (value.length() <= MAX_LEN) {
            return value;
        }
        return value.substring(0, MAX_LEN) + "…";
    }
}
