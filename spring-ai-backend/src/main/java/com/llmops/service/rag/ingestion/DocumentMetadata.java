package com.llmops.service.rag.ingestion;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public record DocumentMetadata(
        String fileName,
        String fileType,
        String mimeType,
        long fileSizeBytes,
        String contentHash,
        int pageCount,
        int charCount,
        int wordCount,
        String documentTitle,
        String summary,
        List<String> keywords,
        String languageHint,
        String ingestedAt) {

    public Map<String, Object> toMap() {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("file_name", fileName);
        map.put("file_type", fileType);
        map.put("mime_type", mimeType);
        map.put("file_size_bytes", fileSizeBytes);
        map.put("content_hash", contentHash);
        map.put("page_count", pageCount);
        map.put("char_count", charCount);
        map.put("word_count", wordCount);
        map.put("document_title", documentTitle);
        map.put("summary", summary);
        map.put("keywords", keywords);
        map.put("language_hint", languageHint);
        map.put("ingested_at", ingestedAt);
        return map;
    }
}
