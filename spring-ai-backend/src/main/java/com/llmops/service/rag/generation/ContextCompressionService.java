package com.llmops.service.rag.generation;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.ScoredChunk;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class ContextCompressionService {

    private final AppProperties props;

    public Map<String, Object> compress(List<ScoredChunk> nodes, String query) {
        Map<String, Object> trace = new LinkedHashMap<>();
        trace.put("enabled", props.contextCompressionEnabled());
        trace.put("input_count", nodes.size());
        int inputChars = nodes.stream().mapToInt(n -> n.text().length()).sum();
        trace.put("input_chars", inputChars);

        if (nodes.isEmpty()) {
            trace.put("output_count", 0);
            trace.put("output_chars", 0);
            trace.put("method", "none");
            return Map.of("chunks", List.<ScoredChunk>of(), "trace", trace);
        }

        if (!props.contextCompressionEnabled()) {
            trace.put("method", "disabled");
            trace.put("output_count", nodes.size());
            trace.put("output_chars", inputChars);
            return Map.of("chunks", nodes, "trace", trace);
        }

        List<ScoredChunk> working = dedupe(nodes, props.contextDedupeThreshold());
        int maxTotal = props.contextMaxChars();
        int perChunkBudget = Math.max(200, maxTotal / Math.max(working.size(), 1));

        List<ScoredChunk> compressed = new ArrayList<>();
        int totalChars = 0;
        for (ScoredChunk node : working) {
            int remaining = maxTotal - totalChars;
            if (remaining <= 0) {
                break;
            }
            int chunkLimit = Math.min(perChunkBudget, remaining);
            String compressedText = compressChunkText(node.text(), query, chunkLimit);
            if (compressedText.isBlank()) {
                continue;
            }
            Document newDoc = new Document(node.document().getId(), compressedText, node.document().getMetadata());
            compressed.add(new ScoredChunk(newDoc, node.score()));
            totalChars += compressedText.length();
        }

        trace.put("method", "dedupe+extractive");
        trace.put("output_count", compressed.size());
        trace.put("output_chars", totalChars);
        trace.put("chars_saved", inputChars - totalChars);
        log.debug(
                "Context compression: {} chunks ({} chars) → {} chunks ({} chars)",
                nodes.size(),
                inputChars,
                compressed.size(),
                totalChars);
        return Map.of("chunks", compressed, "trace", trace);
    }

    private List<ScoredChunk> dedupe(List<ScoredChunk> nodes, double threshold) {
        List<ScoredChunk> kept = new ArrayList<>();
        List<Set<String>> keptTokens = new ArrayList<>();
        for (ScoredChunk node : nodes) {
            Set<String> tokens = RagTextUtils.tokenize(node.text());
            if (tokens.isEmpty()) {
                continue;
            }
            boolean dup = false;
            for (Set<String> existing : keptTokens) {
                if (RagTextUtils.jaccard(tokens, existing) >= threshold) {
                    dup = true;
                    break;
                }
            }
            if (!dup) {
                kept.add(node);
                keptTokens.add(tokens);
            }
        }
        return kept;
    }

    private String compressChunkText(String text, String query, int maxChars) {
        Set<String> queryTokens = RagTextUtils.tokenize(query);
        List<String> sentences = RagTextUtils.splitSentences(text);
        if (sentences.size() <= 1) {
            return text.length() > maxChars ? text.substring(0, maxChars) : text;
        }

        List<Map.Entry<String, Double>> scored = new ArrayList<>();
        for (String sentence : sentences) {
            Set<String> sentTokens = RagTextUtils.tokenize(sentence);
            double score = queryTokens.isEmpty() || sentTokens.isEmpty()
                    ? 0.0
                    : (double) sentTokens.stream().filter(queryTokens::contains).count() / queryTokens.size();
            scored.add(Map.entry(sentence, score));
        }
        scored.sort((a, b) -> Double.compare(b.getValue(), a.getValue()));

        List<String> selected = new ArrayList<>();
        int total = 0;
        for (var entry : scored) {
            if (entry.getValue() <= 0 && !selected.isEmpty()) {
                continue;
            }
            if (total + entry.getKey().length() + 1 > maxChars) {
                break;
            }
            selected.add(entry.getKey());
            total += entry.getKey().length() + 1;
        }
        if (selected.isEmpty()) {
            return text.length() > maxChars ? text.substring(0, maxChars) : text;
        }
        Set<String> selectedSet = Set.copyOf(selected);
        String joined = sentences.stream().filter(selectedSet::contains).collect(java.util.stream.Collectors.joining(" "));
        return joined.length() > maxChars ? joined.substring(0, maxChars) : joined;
    }
}
