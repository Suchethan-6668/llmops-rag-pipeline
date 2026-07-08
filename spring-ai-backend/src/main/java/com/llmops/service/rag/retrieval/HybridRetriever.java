package com.llmops.service.rag.retrieval;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.ScoredChunk;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@Slf4j
public class HybridRetriever {

    private final AppProperties props;
    private final Bm25Cache bm25Cache;

    public void invalidateUser(String userId) {
        bm25Cache.invalidate(userId);
    }

    public List<ScoredChunk> retrieve(
            VectorStore store,
            List<Document> catalog,
            String userId,
            String query,
            int topK,
            Set<String> filenames,
            Set<String> sections) {
        Map<String, Object> trace = new LinkedHashMap<>();
        trace.put("method", "vector_only");
        trace.put("vector_count", 0);
        trace.put("bm25_count", 0);

        List<ScoredChunk> vectorResults = vectorRetrieve(store, query, topK, filenames, sections);
        trace.put("vector_count", vectorResults.size());

        if (!props.hybridRetrievalEnabled()) {
            return vectorResults;
        }

        Bm25Index bm25 = bm25Cache.getOrBuild(userId, catalog);
        List<ScoredChunk> bm25Results = bm25.retrieve(query, topK, filenames, sections);
        trace.put("bm25_count", bm25Results.size());

        if (bm25Results.isEmpty()) {
            return vectorResults;
        }

        List<ScoredChunk> fused =
                ReciprocalRankFusion.fuse(List.of(vectorResults, bm25Results), props.hybridRrfK());
        return fused.stream().limit(topK).toList();
    }

    public Map<String, Object> retrieveMultiQuery(
            VectorStore store,
            List<Document> catalog,
            String userId,
            List<String> queries,
            int topK,
            Set<String> filenames,
            Set<String> sections) {
        int candidateK = Math.max(
                topK, Math.max(topK * props.hybridCandidateMultiplier(), topK * Math.max(1, queries.size())));

        List<List<ScoredChunk>> perQuery = new ArrayList<>();
        List<Map<String, Object>> perQueryTraces = new ArrayList<>();

        for (String queryText : queries) {
            if (queryText == null || queryText.isBlank()) {
                continue;
            }
            List<ScoredChunk> results = retrieve(store, catalog, userId, queryText.strip(), candidateK, filenames, sections);
            perQuery.add(results);
            perQueryTraces.add(Map.of("method", props.hybridRetrievalEnabled() ? "hybrid_rrf" : "vector_only"));
        }

        List<ScoredChunk> merged = ReciprocalRankFusion.mergeQueryResults(perQuery, candidateK, props.hybridRrfK());

        Map<String, Object> aggregate = new LinkedHashMap<>();
        aggregate.put("hybrid_enabled", props.hybridRetrievalEnabled());
        aggregate.put("candidate_k", candidateK);
        aggregate.put("query_count", perQuery.size());
        aggregate.put("pre_fusion_count", perQuery.stream().mapToInt(List::size).sum());
        aggregate.put("post_fusion_count", merged.size());
        aggregate.put("per_query", perQueryTraces);
        aggregate.put("method", props.hybridRetrievalEnabled() ? "hybrid_rrf" : "vector_only");
        aggregate.put("chunks", merged);
        return aggregate;
    }

    private List<ScoredChunk> vectorRetrieve(
            VectorStore store, String query, int topK, Set<String> filenames, Set<String> sections) {
        SearchRequest.Builder req = SearchRequest.builder().query(query).topK(topK);
        if (filenames != null && !filenames.isEmpty()) {
            String filter = filenames.stream()
                    .map(n -> "file_name == '" + n.replace("'", "\\'") + "'")
                    .collect(Collectors.joining(" || "));
            req.filterExpression(filter);
        }

        List<Document> hits = store.similaritySearch(req.build());
        List<ScoredChunk> scored = new ArrayList<>();
        for (int i = 0; i < hits.size(); i++) {
            Document doc = hits.get(i);
            if (!RagTextUtils.matchesMetadataFilter(doc.getMetadata(), null, sections)) {
                continue;
            }
            double rankScore = 1.0 / (i + 1.0);
            scored.add(new ScoredChunk(doc, rankScore));
        }
        return scored;
    }
}
