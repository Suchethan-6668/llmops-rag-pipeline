package com.llmops.service.rag.ingestion;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;

class DocumentLoaderTest {

    @Test
    void resumePdfPassesValidation() throws Exception {
        Path path = Path.of("../data/uploads/Suchethan_Resume.pdf").toAbsolutePath().normalize();
        if (!path.toFile().exists()) {
            return;
        }
        DocumentLoader loader = new DocumentLoader();
        LoadedDocument loaded = loader.load(path, null);
        DocumentValidator validator = new DocumentValidator();

        assertTrue(loaded.charCount() > 100, "expected extractable resume text");
        assertFalse(validator.looksLikeGarbage(loaded.rawText()), "resume should not be flagged as garbage");
    }
}
