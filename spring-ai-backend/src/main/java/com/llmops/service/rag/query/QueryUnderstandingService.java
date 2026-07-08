package com.llmops.service.rag.query;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.RagTypes.QueryUnderstanding;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class QueryUnderstandingService {

    private static final Set<String> STOPWORDS = Set.of(
            "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "from", "as",
            "is", "was", "are", "were", "been", "be", "have", "has", "had", "do", "does", "did", "will", "would",
            "could", "should", "may", "might", "must", "can", "this", "that", "these", "those", "it", "its", "they",
            "them", "their", "we", "our", "you", "your", "what", "which", "who", "whom", "whose", "when", "where",
            "why", "how", "about", "tell", "me", "give", "explain", "describe", "show", "find", "list", "summarize",
            "summary");

    private static final Pattern WORD_RE = Pattern.compile("[a-zA-Z0-9][a-zA-Z0-9\\-_]{2,}");
    private static final Pattern QUOTED_RE = Pattern.compile("\"([^\"]+)\"|'([^']+)'");

    private final AppProperties props;
    private final ChatClient chatClient;

    public QueryUnderstanding understand(String query) {
        String cleaned = query.strip();
        List<String> keywords = extractKeywords(cleaned);
        List<String> entities = extractEntities(cleaned);
        QueryIntent intent = classifyIntentRuleBased(cleaned);
        String method = "rule_based";
        boolean requiresBroad = intent == QueryIntent.SUMMARIZATION
                || intent == QueryIntent.COMPARISON
                || intent == QueryIntent.LIST;

        if (props.queryUseLlmUnderstanding()) {
            QueryUnderstanding llm = llmUnderstand(cleaned, intent, keywords, entities, requiresBroad);
            if (llm != null) {
                return llm;
            }
        }

        return new QueryUnderstanding(cleaned, intent, keywords, entities, requiresBroad, method);
    }

    private QueryUnderstanding llmUnderstand(
            String cleaned,
            QueryIntent fallbackIntent,
            List<String> fallbackKeywords,
            List<String> fallbackEntities,
            boolean fallbackBroad) {
        try {
            String raw = chatClient
                    .prompt()
                    .user(
                            """
                            Analyze this user question for a document Q&A system.
                            Return ONLY valid JSON with keys:
                            intent (one of: factual, summarization, comparison, definition, list, general),
                            keywords (array of strings), entities (array of strings),
                            requires_broad_search (boolean).

                            Question: %s
                            """
                                    .formatted(cleaned))
                    .call()
                    .content();
            if (raw == null) {
                return null;
            }
            raw = raw.strip();
            if (raw.startsWith("```")) {
                raw = raw.substring(raw.indexOf('\n') + 1);
                raw = raw.substring(0, raw.lastIndexOf("```")).strip();
            }
            com.fasterxml.jackson.databind.JsonNode node =
                    new com.fasterxml.jackson.databind.ObjectMapper().readTree(raw);
            QueryIntent intent = QueryIntent.fromString(node.path("intent").asText(fallbackIntent.name()));
            List<String> parsedKeywords = new ArrayList<>();
            node.path("keywords").forEach(n -> parsedKeywords.add(n.asText()));
            List<String> keywords = parsedKeywords.isEmpty() ? fallbackKeywords : parsedKeywords.stream().limit(12).toList();
            List<String> parsedEntities = new ArrayList<>();
            node.path("entities").forEach(n -> parsedEntities.add(n.asText()));
            List<String> entities = parsedEntities.isEmpty() ? fallbackEntities : parsedEntities.stream().limit(8).toList();
            boolean broad = node.path("requires_broad_search").asBoolean(fallbackBroad);
            return new QueryUnderstanding(cleaned, intent, keywords, entities, broad, "llm");
        } catch (Exception ex) {
            log.warn("LLM query understanding failed, using rules: {}", ex.getMessage());
            return null;
        }
    }

    private List<String> extractKeywords(String text, int limit) {
        Matcher matcher = WORD_RE.matcher(text.toLowerCase(Locale.ROOT));
        Set<String> seen = new LinkedHashSet<>();
        List<String> keywords = new ArrayList<>();
        while (matcher.find()) {
            String word = matcher.group();
            if (STOPWORDS.contains(word) || seen.contains(word)) {
                continue;
            }
            seen.add(word);
            keywords.add(word);
            if (keywords.size() >= limit) {
                break;
            }
        }
        return keywords;
    }

    private List<String> extractKeywords(String text) {
        return extractKeywords(text, 12);
    }

    private List<String> extractEntities(String text) {
        List<String> entities = new ArrayList<>();
        Matcher quoted = QUOTED_RE.matcher(text);
        while (quoted.find()) {
            String entity = quoted.group(1) != null ? quoted.group(1) : quoted.group(2);
            if (entity != null && !entity.isBlank()) {
                entities.add(entity.strip());
            }
        }
        Matcher proper = Pattern.compile("\\b[A-Z][a-z]+(?:\\s+[A-Z][a-z]+)+\\b").matcher(text);
        while (proper.find() && entities.size() < 8) {
            String token = proper.group();
            if (!entities.contains(token)) {
                entities.add(token);
            }
        }
        return entities;
    }

    private QueryIntent classifyIntentRuleBased(String query) {
        String lowered = query.toLowerCase(Locale.ROOT).strip();
        if (containsAny(
                lowered,
                "summarize", "summary", "overview", "main points", "key points", "in brief", "tl;dr")) {
            return QueryIntent.SUMMARIZATION;
        }
        if (containsAny(lowered, "compare", "comparison", "difference", "versus", " vs ", " vs.")) {
            return QueryIntent.COMPARISON;
        }
        if (containsAny(lowered, "list ", "enumerate", "what are the", "name all", "show all")) {
            return QueryIntent.LIST;
        }
        if (lowered.startsWith("what is") || lowered.startsWith("what are") || lowered.startsWith("define")) {
            return QueryIntent.DEFINITION;
        }
        if (lowered.startsWith("what")
                || lowered.startsWith("who")
                || lowered.startsWith("when")
                || lowered.startsWith("where")
                || lowered.startsWith("which")
                || lowered.startsWith("how")
                || lowered.startsWith("why")) {
            return QueryIntent.FACTUAL;
        }
        return QueryIntent.GENERAL;
    }

    private boolean containsAny(String text, String... phrases) {
        for (String phrase : phrases) {
            if (text.contains(phrase)) {
                return true;
            }
        }
        return false;
    }
}
