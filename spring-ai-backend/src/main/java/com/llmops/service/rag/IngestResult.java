package com.llmops.service.rag;

import java.util.List;
import java.util.Map;

public record IngestResult(
        String filename,
        String status,
        boolean indexed,
        int chunksAdded,
        int chunksRemoved,
        boolean replaced,
        List<String> duplicateOf,
        int totalChunks,
        String contentHash,
        Map<String, Object> documentMetadata) {}
