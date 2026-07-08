package com.llmops.service.rag.retrieval;

import com.llmops.service.rag.types.ScoredChunk;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Set;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Component;

@Component
@Slf4j
public class Bm25Index {

    private final List<Document> documents = new ArrayList<>();
    private final List<List<String>> corpusTokens = new ArrayList<>();
    private Bm25Okapi bm25;

    public int size() {
        return documents.size();
    }

    public synchronized void rebuild(List<Document> catalog) {
        documents.clear();
        corpusTokens.clear();
        bm25 = null;
        documents.addAll(catalog);
        for (Document doc : catalog) {
            corpusTokens.add(RagTextUtils.tokenizeList(doc.getText() == null ? "" : doc.getText()));
        }
        if (!documents.isEmpty()) {
            bm25 = new Bm25Okapi(corpusTokens);
            log.debug("BM25 index rebuilt with {} chunks.", documents.size());
        }
    }

    public synchronized List<ScoredChunk> retrieve(
            String query, int topK, Set<String> filenames, Set<String> sections) {
        if (bm25 == null || documents.isEmpty()) {
            return List.of();
        }
        List<String> queryTokens = RagTextUtils.tokenizeList(query);
        if (queryTokens.isEmpty()) {
            return List.of();
        }
        double[] scores = bm25.getScores(queryTokens);
        List<ScoredChunk> ranked = new ArrayList<>();
        for (int i = 0; i < documents.size(); i++) {
            if (scores[i] <= 0) {
                continue;
            }
            Document doc = documents.get(i);
            if (!RagTextUtils.matchesMetadataFilter(doc.getMetadata(), filenames, sections)) {
                continue;
            }
            ranked.add(new ScoredChunk(doc, scores[i]));
        }
        ranked.sort(Comparator.comparingDouble(ScoredChunk::score).reversed());
        return ranked.stream().limit(topK).toList();
    }
}
