package com.llmops.service.rag.ingestion;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import com.llmops.service.rag.ingestion.SentenceTextSplitter;
import org.springframework.stereotype.Service;

/** Phase 1 pipeline: load → validate → metadata → chunk → enrich. */
@Service
@RequiredArgsConstructor
@Slf4j
public class IngestionPipeline {

    private final DocumentLoader loader;
    private final DocumentValidator validator;
    private final DocumentMetadataExtractor metadataExtractor;
    private final SentenceTextSplitter textSplitter;
    private final ChunkEnricher chunkEnricher;

    public IngestionResult run(Path path, String userId, String contentHash) throws IOException {
        log.info("Phase 1 ingestion: loading '{}'", path.getFileName());
        LoadedDocument loaded = loader.load(path, contentHash);

        log.debug("Validating text quality for '{}'", path.getFileName());
        validator.validate(loaded);

        log.debug("Extracting document metadata for '{}'", path.getFileName());
        DocumentMetadata docMeta = metadataExtractor.extract(loaded);

        List<Document> rawDocs = loader.toSpringDocuments(loaded);
        List<Document> splitChunks = textSplitter.apply(rawDocs);
        List<Document> chunks = chunkEnricher.enrich(splitChunks, docMeta, userId);

        log.info(
                "Phase 1 complete for '{}': {} chunks, title='{}', keywords={}",
                path.getFileName(),
                chunks.size(),
                docMeta.documentTitle(),
                docMeta.keywords().stream().limit(5).toList());

        return new IngestionResult(chunks, loaded, docMeta);
    }

    public record IngestionResult(List<Document> chunks, LoadedDocument loaded, DocumentMetadata documentMetadata) {}
}
