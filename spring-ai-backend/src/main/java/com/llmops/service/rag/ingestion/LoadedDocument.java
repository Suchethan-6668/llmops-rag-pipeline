package com.llmops.service.rag.ingestion;

import java.util.List;

public record LoadedDocument(
        String fileName,
        String filePath,
        String fileType,
        String mimeType,
        long fileSizeBytes,
        String contentHash,
        List<LoadedPage> pages,
        String rawText) {

    public int pageCount() {
        return pages.size();
    }

    public int charCount() {
        return rawText.length();
    }

    public int wordCount() {
        return rawText.isBlank() ? 0 : rawText.trim().split("\\s+").length;
    }
}
