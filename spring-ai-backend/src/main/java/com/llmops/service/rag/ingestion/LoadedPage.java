package com.llmops.service.rag.ingestion;

import java.util.List;
import java.util.Map;

public record LoadedPage(String text, String pageLabel, String sectionTitle, Map<String, Object> metadata) {
    public LoadedPage(String text, String pageLabel) {
        this(text, pageLabel, null, Map.of());
    }

    public LoadedPage(String text, String pageLabel, String sectionTitle) {
        this(text, pageLabel, sectionTitle, Map.of());
    }
}
