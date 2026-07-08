package com.llmops.service.rag.retrieval;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.ScoredChunk;
import io.github.inference4j.nlp.MiniLMSearchReranker;
import io.github.inference4j.nlp.SearchReranker;
import jakarta.annotation.PreDestroy;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * FlashRank-compatible cross-encoder reranker using ONNX Runtime (ms-marco-MiniLM-L-6-v2).
 * Mirrors {@code backend/rag/retrieval/reranker.py}.
 */
@Component
@Slf4j
public class FlashRankOnnxReranker {

    private final AppProperties props;
    private final Object lock = new Object();
    private SearchReranker ranker;
    private boolean loadAttempted;

    public FlashRankOnnxReranker(AppProperties props) {
        this.props = props;
    }

    public boolean isAvailable() {
        return getRanker().isPresent();
    }

    public List<ScoredChunk> rerank(String query, List<ScoredChunk> candidates, int topK) {
        Optional<SearchReranker> handle = getRanker();
        if (handle.isEmpty()) {
            return List.of();
        }

        SearchReranker reranker = handle.get();
        List<String> passages = new ArrayList<>(candidates.size());
        for (ScoredChunk candidate : candidates) {
            String text = candidate.text();
            if (text.length() > props.rerankMaxLength()) {
                text = text.substring(0, props.rerankMaxLength());
            }
            passages.add(text);
        }

        float[] scores = reranker.scoreBatch(query, passages);
        List<ScoredChunk> scored = new ArrayList<>(candidates.size());
        for (int i = 0; i < candidates.size(); i++) {
            scored.add(new ScoredChunk(candidates.get(i).document(), scores[i]));
        }
        scored.sort(Comparator.comparingDouble(ScoredChunk::score).reversed());
        return scored.stream().limit(topK).toList();
    }

    private Optional<SearchReranker> getRanker() {
        if (!props.rerankEnabled()) {
            return Optional.empty();
        }
        synchronized (lock) {
            if (ranker != null) {
                return Optional.of(ranker);
            }
            if (loadAttempted) {
                return Optional.empty();
            }
            loadAttempted = true;
            try {
                ranker = MiniLMSearchReranker.builder().build();
                log.info("FlashRank ONNX reranker loaded: {}", props.rerankModel());
                return Optional.of(ranker);
            } catch (Exception ex) {
                log.warn("Failed to load FlashRank ONNX reranker: {}", ex.getMessage());
                return Optional.empty();
            }
        }
    }

    @PreDestroy
    public void close() {
        synchronized (lock) {
            if (ranker != null) {
                try {
                    ranker.close();
                } catch (Exception ex) {
                    log.debug("Error closing ONNX reranker: {}", ex.getMessage());
                }
                ranker = null;
            }
        }
    }
}
