package com.llmops.service.rag.types;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class RagTypes {

    private RagTypes() {}

    public record QueryUnderstanding(
            String originalQuery,
            QueryIntent intent,
            List<String> keywords,
            List<String> entities,
            boolean requiresBroadSearch,
            String method) {
        public QueryUnderstanding(String originalQuery, QueryIntent intent) {
            this(originalQuery, intent, List.of(), List.of(), false, "rule_based");
        }
    }

    public record QueryTransformation(List<String> retrievalQueries, String hydePassage, String method) {
        public QueryTransformation(List<String> retrievalQueries) {
            this(retrievalQueries, null, "multi_query");
        }
    }

    public record RouteDecision(
            List<String> targetFilenames,
            List<String> targetSections,
            boolean searchAll,
            double confidence,
            String reason) {
        public RouteDecision(List<String> targetFilenames, boolean searchAll, double confidence, String reason) {
            this(targetFilenames, List.of(), searchAll, confidence, reason);
        }
    }

    public record DocumentCatalogEntry(
            String fileName,
            String documentTitle,
            List<String> keywords,
            String fileType,
            List<String> sectionTitles) {}

    public record QueryPipelineResult(
            QueryUnderstanding understanding,
            QueryTransformation transformation,
            RouteDecision routing) {
        public Map<String, Object> toTrace() {
            Map<String, Object> trace = new LinkedHashMap<>();
            trace.put("intent", understanding.intent().name().toLowerCase());
            trace.put("keywords", understanding.keywords());
            trace.put("entities", understanding.entities());
            trace.put("understanding_method", understanding.method());
            trace.put("retrieval_queries", transformation.retrievalQueries());
            trace.put("hyde_enabled", transformation.hydePassage() != null);
            trace.put("routed_filenames", routing.targetFilenames());
            trace.put("routed_sections", routing.targetSections());
            trace.put("search_all", routing.searchAll());
            trace.put("routing_confidence", routing.confidence());
            trace.put("routing_reason", routing.reason());
            return trace;
        }
    }

    public record RetrievalResult(
            List<ScoredChunk> chunks, Map<String, Object> hybridTrace, Map<String, Object> rerankTrace) {
        public Map<String, Object> toTrace() {
            return Map.of(
                    "hybrid", hybridTrace,
                    "rerank", rerankTrace,
                    "final_count", chunks.size());
        }
    }

    public record ValidationResult(
            boolean passed,
            double faithfulnessScore,
            double relevanceScore,
            String method,
            List<String> warnings,
            String actionTaken,
            double minFaithfulness,
            double minRelevance) {

        public ValidationResult(
                boolean passed,
                double faithfulnessScore,
                double relevanceScore,
                String method,
                List<String> warnings,
                String actionTaken) {
            this(passed, faithfulnessScore, relevanceScore, method, warnings, actionTaken, 0.0, 0.0);
        }

        public Map<String, Object> toTrace() {
            Map<String, Object> trace = new LinkedHashMap<>();
            trace.put("passed", passed);
            trace.put("faithfulness_score", Math.round(faithfulnessScore * 10000.0) / 10000.0);
            trace.put("relevance_score", Math.round(relevanceScore * 10000.0) / 10000.0);
            trace.put("method", method);
            trace.put("warnings", warnings);
            trace.put("action_taken", actionTaken);
            trace.put("min_faithfulness", minFaithfulness);
            trace.put("min_relevance", minRelevance);
            return trace;
        }
    }

    public record GenerationPrepareResult(
            List<ScoredChunk> compressedChunks,
            String promptInstruction,
            Map<String, String> promptMetadata,
            Map<String, Object> compressionTrace) {}
}
