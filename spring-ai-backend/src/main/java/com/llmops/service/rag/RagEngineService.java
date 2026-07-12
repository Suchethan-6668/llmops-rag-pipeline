package com.llmops.service.rag;

import com.llmops.config.AppProperties;
import com.llmops.instrumentation.RagTracingService;
import com.llmops.service.rag.ingestion.DocumentLoader;
import com.llmops.service.rag.ingestion.IngestionPipeline;
import com.llmops.service.rag.generation.GenerationPipeline;
import com.llmops.service.rag.query.QueryPipeline;
import com.llmops.service.rag.retrieval.RetrievalPipeline;
import com.llmops.service.rag.types.RagTypes.GenerationPrepareResult;
import com.llmops.service.rag.types.RagTypes.QueryPipelineResult;
import com.llmops.service.rag.types.RagTypes.ValidationResult;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.ScoredChunk;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.document.Document;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class RagEngineService {

    private final ChatClient chatClient;
    private final DocumentLoader documentLoader;
    private final IngestionPipeline ingestionPipeline;
    private final UserVectorStoreRegistry storeRegistry;
    private final AppProperties props;
    private final QueryPipeline queryPipeline;
    private final RetrievalPipeline retrievalPipeline;
    private final GenerationPipeline generationPipeline;
    private final RagTracingService tracingService;

    @Value("${spring.ai.google.genai.chat.options.model}")
    private String llmModel;

    @Value("${spring.ai.google.genai.embedding.text.options.model}")
    private String embeddingModel;

    private volatile boolean globalsConfigured;
    /** Per-user locks so one tenant's ingest/query does not block others. */
    private final ConcurrentHashMap<String, Object> userLocks = new ConcurrentHashMap<>();

    private Object lockFor(String userId) {
        return userLocks.computeIfAbsent(userId, id -> new Object());
    }

    public void warmup() {
        globalsConfigured = true;
        props.dataPath();
        props.chromaPath();
    }

    public Map<String, Object> globalStatus() {
        Map<String, Object> status = new LinkedHashMap<>();
        status.put("globals_configured", globalsConfigured);
        status.put("active_user_indexes", storeRegistry.activeUserCount());
        status.put("llm_model", llmModel);
        status.put("embedding_model", embeddingModel);
        status.put("chroma_path", props.chromaPath().toString());
        return status;
    }

    public IngestResult ingestFile(String filePath, String userId, boolean force) {
        synchronized (lockFor(userId)) {
            return ingestFileLocked(filePath, userId, force);
        }
    }

    private IngestResult ingestFileLocked(String filePath, String userId, boolean force) {
        Path path = Path.of(filePath).toAbsolutePath().normalize();
        if (!Files.exists(path)) {
            throw new IllegalArgumentException("File to ingest does not exist: " + path);
        }

        UserVectorStoreRegistry.HeldStore held = storeRegistry.get(userId);
        markGlobalsConfigured();
        String contentHash = documentLoader.computeContentHash(path);
        IndexSignature signature = indexSignature(held);

        String fileName = path.getFileName().toString();
        String existingHash = signature.nameToHash().get(fileName);
        boolean nameExists = signature.nameToHash().containsKey(fileName);

        if (nameExists && contentHash.equals(existingHash)) {
            log.info("Skipped '{}': identical content already indexed (unchanged).", fileName);
            return new IngestResult(
                    fileName, "unchanged", true, 0, 0, false, List.of(), held.size(), contentHash, null);
        }

        List<String> duplicateOf = signature.hashToNames().getOrDefault(contentHash, Set.of()).stream()
                .filter(n -> !n.equals(fileName))
                .sorted()
                .toList();

        if (!duplicateOf.isEmpty() && !nameExists && !force) {
            log.info("Holding '{}': content duplicates {} (awaiting confirmation).", fileName, duplicateOf);
            return new IngestResult(
                    fileName, "duplicate", false, 0, 0, false, duplicateOf, held.size(), contentHash, null);
        }

        IngestionPipeline.IngestionResult ingestion;
        try {
            ingestion = ingestionPipeline.run(path, userId, contentHash);
        } catch (IOException ex) {
            throw new IllegalStateException("Failed to load document: " + fileName, ex);
        }

        List<Document> chunks = ingestion.chunks();
        Map<String, Object> docMetadata = ingestion.documentMetadata().toMap();

        int removed = 0;
        if (nameExists) {
            removed = held.deleteByFileName(fileName);
            log.info("Replacing '{}': removed {} existing chunk(s) before re-index.", fileName, removed);
        }

        if (!chunks.isEmpty()) {
            addInBatches(held, chunks, userId);
        }
        // Always invalidate BM25 — including reindex that only removed chunks.
        retrievalPipeline.invalidateUser(userId);

        String status = removed > 0 ? "reindexed" : "indexed";
        log.info("Ingested '{}' ({}) for user {}: {} new chunks.", fileName, status, userId, chunks.size());

        return new IngestResult(
                fileName,
                status,
                true,
                chunks.size(),
                removed,
                removed > 0,
                duplicateOf,
                held.size(),
                contentHash,
                docMetadata);
    }

    public RagQueryResult query(
            String question,
            Integer topK,
            String userId,
            String threadId,
            List<String> documentFilenames) {
        if (userId == null || userId.isBlank()) {
            throw new IllegalArgumentException("user_id is required for queries.");
        }
        if (question == null || question.isBlank()) {
            throw new IllegalArgumentException("Query string must not be empty.");
        }

        synchronized (lockFor(userId)) {
            return tracingService.traceRagQuery(
                    question,
                    userId,
                    threadId,
                    () -> runQuery(question, topK, userId, documentFilenames),
                    RagQueryResult::answer);
        }
    }

    private RagQueryResult runQuery(
            String question, Integer topK, String userId, List<String> documentFilenames) {
        UserVectorStoreRegistry.HeldStore held = storeRegistry.get(userId);
        markGlobalsConfigured();
        if (storeRegistry.documentCount(userId) == 0) {
            return new RagQueryResult(
                    "No documents have been indexed yet. Please upload a document before asking questions.",
                    List.of(),
                    0,
                    null,
                    null);
        }

        int effectiveTopK = topK != null ? topK : props.topKRetrieval();
        String trimmedQuestion = question.strip();

        QueryPipelineResult pipelineResult =
                queryPipeline.run(trimmedQuestion, held.catalog(), documentFilenames);

        Set<String> targetFilenames = null;
        Set<String> targetSections = null;
        if (!pipelineResult.routing().searchAll()) {
            if (!pipelineResult.routing().targetFilenames().isEmpty()) {
                targetFilenames = Set.copyOf(pipelineResult.routing().targetFilenames());
            }
            if (!pipelineResult.routing().targetSections().isEmpty()) {
                targetSections = Set.copyOf(pipelineResult.routing().targetSections());
            }
        }
        final Set<String> filenamesFilter = targetFilenames;
        final Set<String> sectionsFilter = targetSections;

        List<String> retrievalQueries = pipelineResult.transformation().retrievalQueries();
        if (retrievalQueries.isEmpty()) {
            retrievalQueries = List.of(trimmedQuestion);
        }
        final List<String> queriesForRetrieval = List.copyOf(retrievalQueries);

        var retrievalResult = retryWithBackoff(
                () -> retrievalPipeline.retrieve(
                        held.vectorStore(),
                        held.catalog(),
                        userId,
                        queriesForRetrieval,
                        trimmedQuestion,
                        effectiveTopK,
                        filenamesFilter,
                        sectionsFilter),
                "Hybrid retrieval + reranking");

        if (retrievalResult.chunks().isEmpty()) {
            return new RagQueryResult(
                    "I could not find relevant information in the indexed documents.",
                    List.of(),
                    0,
                    Map.of("query", pipelineResult.toTrace(), "retrieval", retrievalResult.toTrace()),
                    null);
        }

        QueryIntent intent = pipelineResult.understanding().intent();
        GenerationPrepareResult genPrepare = generationPipeline.prepare(trimmedQuestion, retrievalResult.chunks(), intent);

        String prompt = generationPipeline.buildPrompt(trimmedQuestion, genPrepare, intent);
        String answer = synthesizeWithRetry(prompt);
        if (answer == null || answer.isBlank()) {
            answer = "I could not find an answer in the indexed documents.";
        }

        List<String> contexts =
                genPrepare.compressedChunks().stream().map(ScoredChunk::text).filter(s -> !s.isBlank()).toList();

        var finalizeResult = generationPipeline.finalize(trimmedQuestion, answer.strip(), contexts);
        String finalAnswer = finalizeResult.answer();
        ValidationResult validation = finalizeResult.validation();

        Map<String, Object> queryTrace = new LinkedHashMap<>(pipelineResult.toTrace());
        queryTrace.put("retrieval", retrievalResult.toTrace());
        queryTrace.put("generation", generationPipeline.generationTrace(genPrepare, validation));

        return new RagQueryResult(
                finalAnswer.strip(),
                contexts,
                contexts.size(),
                queryTrace,
                validation.toTrace());
    }

    public void deleteDocument(String fileName, String userId) {
        synchronized (lockFor(userId)) {
            UserVectorStoreRegistry.HeldStore held = storeRegistry.get(userId);
            markGlobalsConfigured();
            held.deleteByFileName(fileName);
            storeRegistry.save(userId);
            retrievalPipeline.invalidateUser(userId);
        }
    }

    public void purgeUser(String userId) {
        synchronized (lockFor(userId)) {
            storeRegistry.purgeUser(userId);
            retrievalPipeline.invalidateUser(userId);
            userLocks.remove(userId);
        }
    }

    public String vectorStoreBackend() {
        return storeRegistry.backendName();
    }

    public Map<String, Object> status(String userId) {
        UserVectorStoreRegistry.HeldStore held = storeRegistry.get(userId);
        markGlobalsConfigured();
        return Map.of(
                "vectorStore",
                storeRegistry.backendName(),
                "documentCount",
                held.size(),
                "collection",
                props.userChromaCollection(userId),
                "pipeline",
                Map.of(
                        "query", props.queryPipelineEnabled(),
                        "hybrid", props.hybridRetrievalEnabled(),
                        "rerank", props.rerankEnabled(),
                        "generation", props.generationPipelineEnabled(),
                        "validation", props.validationEnabled()));
    }

    private void addInBatches(UserVectorStoreRegistry.HeldStore held, List<Document> chunks, String userId) {
        int batchSize = Math.max(1, props.embedBatchSize());
        for (int start = 0; start < chunks.size(); start += batchSize) {
            int end = Math.min(start + batchSize, chunks.size());
            List<Document> batch = chunks.subList(start, end);
            int batchNo = (start / batchSize) + 1;
            retryWithBackoff(
                    () -> {
                        held.add(batch);
                        return null;
                    },
                    "Embedding batch " + batchNo + " (" + batch.size() + " chunks)");
            if (end < chunks.size() && props.embedBatchDelaySeconds() > 0) {
                sleep((long) (props.embedBatchDelaySeconds() * 1000));
            }
        }
        storeRegistry.save(userId);
    }

    private void markGlobalsConfigured() {
        globalsConfigured = true;
    }

    private <T> T retryWithBackoff(java.util.function.Supplier<T> action, String what) {
        int maxRetries = Math.max(1, props.embedMaxRetries());
        double delay = Math.max(0.5, props.embedRetryBaseDelaySeconds());
        Exception last = null;
        for (int attempt = 1; attempt <= maxRetries; attempt++) {
            try {
                return action.get();
            } catch (Exception ex) {
                last = ex;
                if (!isRateLimitError(ex) || attempt == maxRetries) {
                    throw ex;
                }
                long waitMs = (long) (Math.min(delay, props.embedRetryMaxDelaySeconds()) * 1000);
                log.warn("{} hit a rate limit (attempt {}/{}). Backing off {}ms.", what, attempt, maxRetries, waitMs);
                sleep(waitMs);
                delay *= 2;
            }
        }
        throw new IllegalStateException(what + " failed after retries", last);
    }

    private String synthesizeWithRetry(String prompt) {
        int maxRetries = Math.max(1, props.embedMaxRetries());
        double delay = Math.max(0.5, props.embedRetryBaseDelaySeconds());
        Exception last = null;
        for (int attempt = 1; attempt <= maxRetries; attempt++) {
            try {
                return chatClient.prompt().user(prompt).call().content();
            } catch (Exception ex) {
                last = ex;
                if (!isRateLimitError(ex) || attempt == maxRetries) {
                    throw ex;
                }
                long waitMs = (long) (Math.min(delay, props.embedRetryMaxDelaySeconds()) * 1000);
                log.warn(
                        "LLM synthesis hit rate limit (attempt {}/{}). Backing off {}ms.",
                        attempt,
                        maxRetries,
                        waitMs);
                sleep(waitMs);
                delay *= 2;
            }
        }
        throw new IllegalStateException("LLM synthesis failed", last);
    }

    private boolean isRateLimitError(Exception ex) {
        String name = ex.getClass().getSimpleName().toLowerCase();
        if (name.contains("resourceexhausted") || name.contains("ratelimit") || name.contains("toomanyrequests")) {
            return true;
        }
        String msg = String.valueOf(ex.getMessage()).toLowerCase();
        return msg.contains("429")
                || msg.contains("quota")
                || msg.contains("rate limit")
                || msg.contains("resource exhausted");
    }

    private void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        }
    }

    private IndexSignature indexSignature(UserVectorStoreRegistry.HeldStore held) {
        Map<String, String> nameToHash = new HashMap<>();
        Map<String, Set<String>> hashToNames = new HashMap<>();
        for (Document d : held.catalog()) {
            Object nameObj = d.getMetadata().get("file_name");
            Object hashObj = d.getMetadata().get("content_hash");
            if (!(nameObj instanceof String name)) {
                continue;
            }
            String hash = hashObj instanceof String s ? s : null;
            if (!nameToHash.containsKey(name) || (nameToHash.get(name) == null && hash != null)) {
                nameToHash.put(name, hash);
            }
            if (hash != null) {
                hashToNames.computeIfAbsent(hash, k -> new HashSet<>()).add(name);
            }
        }
        return new IndexSignature(nameToHash, hashToNames);
    }

    private record IndexSignature(Map<String, String> nameToHash, Map<String, Set<String>> hashToNames) {}
}
