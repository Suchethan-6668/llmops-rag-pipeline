package com.llmops.service.rag.retrieval;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.ScoredChunk;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/** Step 7: FlashRank cross-encoder reranking with lexical fallback. */
@Component
@RequiredArgsConstructor
@Slf4j
public class PassageReranker {

    private final AppProperties props;
    private final FlashRankOnnxReranker flashRankReranker;

    public Map<String, Object> rerank(String query, List<ScoredChunk> candidates, int topK) {
        Map<String, Object> trace = new LinkedHashMap<>();
        trace.put("rerank_enabled", props.rerankEnabled());
        trace.put("rerank_model", props.rerankModel());
        trace.put("input_count", candidates.size());
        trace.put("output_count", Math.min(candidates.size(), topK));
        trace.put("method", "score_order");

        if (candidates.isEmpty()) {
            return Map.of("chunks", List.<ScoredChunk>of(), "trace", trace);
        }

        if (!props.rerankEnabled() || candidates.size() <= topK) {
            trace.put("method", "skipped");
            trace.put("reason", "disabled_or_few_candidates");
            return Map.of("chunks", candidates.stream().limit(topK).toList(), "trace", trace);
        }

        if (flashRankReranker.isAvailable()) {
            try {
                List<ScoredChunk> reranked = flashRankReranker.rerank(query, candidates, topK);
                trace.put("method", "flashrank");
                trace.put("output_count", reranked.size());
                return Map.of("chunks", reranked, "trace", trace);
            } catch (Exception ex) {
                log.warn("FlashRank reranking failed, using fallback: {}", ex.getMessage());
                trace.put("reason", "rerank_error:" + ex.getMessage());
            }
        } else {
            trace.put("reason", "ranker_unavailable");
        }

        List<ScoredChunk> lexical = lexicalRerank(query, candidates, topK);
        trace.put("method", "score_order");
        trace.put("output_count", lexical.size());
        return Map.of("chunks", lexical, "trace", trace);
    }

    private List<ScoredChunk> lexicalRerank(String query, List<ScoredChunk> candidates, int topK) {
        Set<String> queryTokens = RagTextUtils.tokenize(query);
        List<ScoredChunk> reranked = new ArrayList<>();
        for (ScoredChunk candidate : candidates) {
            String text = candidate.text();
            if (text.length() > props.rerankMaxLength()) {
                text = text.substring(0, props.rerankMaxLength());
            }
            double lexical = lexicalScore(queryTokens, RagTextUtils.tokenize(text));
            double combined = 0.55 * lexical + 0.45 * normalize(candidate.score());
            reranked.add(new ScoredChunk(candidate.document(), combined));
        }
        reranked.sort(Comparator.comparingDouble(ScoredChunk::score).reversed());
        return reranked.stream().limit(topK).toList();
    }

    private double lexicalScore(Set<String> queryTokens, Set<String> passageTokens) {
        if (queryTokens.isEmpty() || passageTokens.isEmpty()) {
            return 0.0;
        }
        long overlap = queryTokens.stream().filter(passageTokens::contains).count();
        return (double) overlap / queryTokens.size();
    }

    private double normalize(double score) {
        return score / (score + 1.0);
    }
}
