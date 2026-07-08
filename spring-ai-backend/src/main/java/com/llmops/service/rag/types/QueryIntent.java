package com.llmops.service.rag.types;

public enum QueryIntent {
    FACTUAL,
    SUMMARIZATION,
    COMPARISON,
    DEFINITION,
    LIST,
    GENERAL;

    public static QueryIntent fromString(String raw) {
        if (raw == null || raw.isBlank()) {
            return GENERAL;
        }
        try {
            return QueryIntent.valueOf(raw.trim().toUpperCase());
        } catch (IllegalArgumentException ex) {
            return GENERAL;
        }
    }
}
