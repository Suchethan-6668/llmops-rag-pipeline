package com.llmops.service.rag.retrieval;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.RagTypes.RetrievalResult;
import com.llmops.service.rag.types.ScoredChunk;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class RetrievalPipeline {

    private final AppProperties props;
    private final HybridRetriever hybridRetriever;
    private final PassageReranker passageReranker;

    public void invalidateUser(String userId) {
        hybridRetriever.invalidateUser(userId);
    }

    @SuppressWarnings("unchecked")
    public RetrievalResult retrieve(
            VectorStore store,
            List<Document> catalog,
            String userId,
            List<String> queries,
            String originalQuery,
            int topK,
            Set<String> filenames,
            Set<String> sections) {
        List<String> effectiveQueries = queries == null || queries.isEmpty() ? List.of(originalQuery) : queries;

        Map<String, Object> hybridAggregate =
                hybridRetriever.retrieveMultiQuery(store, catalog, userId, effectiveQueries, topK, filenames, sections);
        List<ScoredChunk> candidates = (List<ScoredChunk>) hybridAggregate.get("chunks");

        int rerankInputK = Math.min(
                candidates.size(), Math.max(topK, topK * props.hybridCandidateMultiplier()));
        List<ScoredChunk> rerankCandidates = candidates.stream().limit(rerankInputK).toList();

        Map<String, Object> rerankResult = passageReranker.rerank(originalQuery, rerankCandidates, topK);
        List<ScoredChunk> finalChunks = (List<ScoredChunk>) rerankResult.get("chunks");

        Map<String, Object> hybridTrace = new LinkedHashMap<>(hybridAggregate);
        hybridTrace.remove("chunks");

        log.info(
                "Retrieval pipeline: hybrid={} → {} candidates → rerank={} → {} final",
                hybridTrace.get("method"),
                candidates.size(),
                ((Map<?, ?>) rerankResult.get("trace")).get("method"),
                finalChunks.size());

        return new RetrievalResult(finalChunks, hybridTrace, (Map<String, Object>) rerankResult.get("trace"));
    }
}
