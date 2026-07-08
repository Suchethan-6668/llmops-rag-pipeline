package com.llmops.service.rag.ingestion;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Component;

/** Step 2b: stamp chunk-level metadata on every indexed node. */
@Component
public class ChunkEnricher {

    public List<Document> enrich(List<Document> chunks, DocumentMetadata docMeta, String userId) {
        int total = chunks.size();
        List<Document> enriched = new ArrayList<>(total);
        for (int index = 0; index < chunks.size(); index++) {
            Document chunk = chunks.get(index);
            String text = chunk.getText() == null ? "" : chunk.getText();
            Map<String, Object> meta = new HashMap<>(chunk.getMetadata());
            meta.put("file_name", docMeta.fileName());
            meta.put("file_type", docMeta.fileType());
            meta.put("content_hash", docMeta.contentHash());
            meta.put("user_id", userId);
            meta.put("chunk_index", index);
            meta.put("total_chunks", total);
            meta.put("document_title", docMeta.documentTitle());
            meta.put("keywords", docMeta.keywords().stream().limit(10).collect(Collectors.joining(",")));
            meta.put("char_count", text.length());
            meta.put("word_count", text.isBlank() ? 0 : text.trim().split("\\s+").length);
            meta.put("ingested_at", docMeta.ingestedAt());
            if (!meta.containsKey("page_label")) {
                meta.put("page_label", "");
            }
            if (!meta.containsKey("section_title")) {
                meta.put("section_title", "");
            }
            enriched.add(new Document(chunk.getId(), text, meta));
        }
        return enriched;
    }
}
