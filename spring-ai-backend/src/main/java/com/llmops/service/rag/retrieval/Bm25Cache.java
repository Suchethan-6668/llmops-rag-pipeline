package com.llmops.service.rag.retrieval;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
public class Bm25Cache {

    private final Map<String, Bm25Index> indexes = new ConcurrentHashMap<>();

    public Bm25Index getOrBuild(String userId, java.util.List<Document> catalog) {
        return indexes.compute(
                userId,
                (id, existing) -> {
                    if (existing != null && existing.size() == catalog.size() && existing.size() > 0) {
                        return existing;
                    }
                    Bm25Index index = new Bm25Index();
                    index.rebuild(catalog);
                    return index;
                });
    }

    public void invalidate(String userId) {
        indexes.remove(userId);
    }
}
