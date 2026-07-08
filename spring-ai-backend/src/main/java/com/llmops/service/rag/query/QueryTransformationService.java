package com.llmops.service.rag.query;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.RagTypes.QueryTransformation;
import com.llmops.service.rag.types.RagTypes.QueryUnderstanding;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class QueryTransformationService {

    private final AppProperties props;
    private final ChatClient chatClient;

    public QueryTransformation transform(QueryUnderstanding understanding) {
        List<String> queries = new ArrayList<>();
        queries.add(understanding.originalQuery());

        String keywordVariant = keywordQuery(understanding);
        if (!keywordVariant.equalsIgnoreCase(understanding.originalQuery())) {
            queries.add(keywordVariant);
        }

        String rephrase = intentRephrase(understanding);
        if (rephrase != null) {
            Set<String> lower = new LinkedHashSet<>();
            queries.forEach(q -> lower.add(q.toLowerCase(Locale.ROOT)));
            if (!lower.contains(rephrase.toLowerCase(Locale.ROOT))) {
                queries.add(rephrase);
            }
        }

        int maxQueries = Math.max(1, props.queryMultiQueryCount());
        if (queries.size() > maxQueries) {
            queries = new ArrayList<>(queries.subList(0, maxQueries));
        }

        String hydePassage = null;
        String method = "multi_query";
        if (props.queryUseHyde()) {
            hydePassage = generateHyde(understanding);
            if (hydePassage != null) {
                queries.add(hydePassage);
                method = "multi_query+hyde";
            }
        }

        log.debug("Query transformation: {} retrieval queries (method={})", queries.size(), method);
        return new QueryTransformation(queries, hydePassage, method);
    }

    private String keywordQuery(QueryUnderstanding understanding) {
        List<String> parts = new ArrayList<>(understanding.keywords().stream().limit(6).toList());
        if (!understanding.entities().isEmpty()) {
            parts.addAll(0, understanding.entities().stream().limit(3).toList());
        }
        return parts.isEmpty() ? understanding.originalQuery() : String.join(" ", parts);
    }

    private String intentRephrase(QueryUnderstanding understanding) {
        String query = understanding.originalQuery();
        return switch (understanding.intent()) {
            case SUMMARIZATION -> {
                String topic = understanding.keywords().stream().limit(4).reduce((a, b) -> a + " " + b).orElse(query);
                yield "main points and overview of " + topic;
            }
            case DEFINITION -> {
                String topic = understanding.entities().isEmpty()
                        ? understanding.keywords().stream().limit(3).reduce((a, b) -> a + " " + b).orElse(query)
                        : understanding.entities().getFirst();
                yield "definition and explanation of " + topic;
            }
            case LIST -> {
                String topic = understanding.keywords().stream().limit(4).reduce((a, b) -> a + " " + b).orElse(query);
                yield "list of items related to " + topic;
            }
            case COMPARISON -> "differences and similarities: " + query;
            default -> null;
        };
    }

    private String generateHyde(QueryUnderstanding understanding) {
        try {
            String passage = chatClient
                    .prompt()
                    .user(
                            """
                            Write a short factual paragraph (3-5 sentences) that would appear in a
                            document and directly answer the following question.
                            Do not say you don't know — write as if the answer exists in a real document.

                            Question: %s
                            """
                                    .formatted(understanding.originalQuery()))
                    .call()
                    .content();
            if (passage != null && passage.strip().length() > 40) {
                return passage.strip();
            }
        } catch (Exception ex) {
            log.warn("HyDE generation failed: {}", ex.getMessage());
        }
        return null;
    }
}
