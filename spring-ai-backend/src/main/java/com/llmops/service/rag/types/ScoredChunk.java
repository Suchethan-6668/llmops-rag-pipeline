package com.llmops.service.rag.types;

import org.springframework.ai.document.Document;

/** Retrieved chunk with a fusion / rerank score. */
public record ScoredChunk(Document document, double score) {
    public String id() {
        return document.getId();
    }

    public String text() {
        return document.getText() == null ? "" : document.getText();
    }
}
