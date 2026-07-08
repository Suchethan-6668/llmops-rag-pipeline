package com.llmops.service.rag;

import com.llmops.entity.DocumentEntity;
import com.llmops.repository.DocumentRepository;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/**
 * Postgres already has document rows from FastAPI; Spring keeps a separate file-backed
 * vector index. On startup, re-ingest any uploaded files that are not yet in that index.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class VectorStoreBackfill {

    private final DocumentRepository documentRepository;
    private final RagEngineService ragEngine;
    private final UserVectorStoreRegistry storeRegistry;

    @EventListener(ApplicationReadyEvent.class)
    public void backfill() {
        List<DocumentEntity> docs = documentRepository.findAll();
        if (docs.isEmpty()) {
            return;
        }

        int indexed = 0;
        int skipped = 0;
        int failed = 0;

        for (DocumentEntity doc : docs) {
            String userId = doc.getOwner().getId().toString();
            Path path = Path.of(doc.getStoragePath());
            if (!Files.isRegularFile(path)) {
                log.warn(
                        "Skip backfill for '{}': file missing at {}",
                        doc.getFilename(),
                        doc.getStoragePath());
                failed++;
                continue;
            }

            UserVectorStoreRegistry.HeldStore held = storeRegistry.get(userId);
            boolean alreadyPresent = held.catalog().stream()
                    .anyMatch(d -> doc.getFilename().equals(d.getMetadata().get("file_name")));
            if (alreadyPresent) {
                skipped++;
                continue;
            }

            try {
                log.info("Backfilling '{}' for user {} into Spring vector store…", doc.getFilename(), userId);
                IngestResult result = ragEngine.ingestFile(path.toString(), userId, true);
                if (result.indexed() && result.chunksAdded() > 0) {
                    doc.setChunkCount(result.chunksAdded());
                    documentRepository.save(doc);
                }
                indexed++;
            } catch (Exception ex) {
                failed++;
                log.error(
                        "Failed to backfill '{}': {}",
                        doc.getFilename(),
                        ex.getMessage(),
                        ex);
            }
        }

        log.info(
                "Vector store backfill complete: indexed={}, already-present={}, failed={}",
                indexed,
                skipped,
                failed);
    }
}
