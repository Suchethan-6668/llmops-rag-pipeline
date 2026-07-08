package com.llmops.service.rag.retrieval;

import com.llmops.service.rag.types.ScoredChunk;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Reciprocal Rank Fusion for hybrid and multi-query retrieval. */
public final class ReciprocalRankFusion {

    private ReciprocalRankFusion() {}

    public static List<ScoredChunk> fuse(List<List<ScoredChunk>> resultLists, int rrfK) {
        Map<String, Double> fusedScores = new LinkedHashMap<>();
        Map<String, ScoredChunk> chunksById = new LinkedHashMap<>();

        for (List<ScoredChunk> results : resultLists) {
            for (int rank = 0; rank < results.size(); rank++) {
                ScoredChunk chunk = results.get(rank);
                String id = chunk.id();
                chunksById.put(id, chunk);
                fusedScores.merge(id, 1.0 / (rrfK + rank + 1), Double::sum);
            }
        }

        return fusedScores.entrySet().stream()
                .sorted(Map.Entry.<String, Double>comparingByValue(Comparator.reverseOrder()))
                .map(e -> new ScoredChunk(chunksById.get(e.getKey()).document(), e.getValue()))
                .toList();
    }

    public static List<ScoredChunk> mergeQueryResults(List<List<ScoredChunk>> perQuery, int topK, int rrfK) {
        if (perQuery.isEmpty()) {
            return List.of();
        }
        if (perQuery.size() == 1) {
            return perQuery.getFirst().stream().limit(topK).toList();
        }
        return fuse(perQuery, rrfK).stream().limit(topK).toList();
    }
}
