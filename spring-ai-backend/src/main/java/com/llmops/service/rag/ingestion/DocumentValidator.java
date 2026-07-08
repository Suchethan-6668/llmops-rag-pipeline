package com.llmops.service.rag.ingestion;

import org.springframework.stereotype.Component;

/** Step 1b: reject garbled / scanned PDF text before indexing. */
@Component
public class DocumentValidator {

    public void validate(LoadedDocument loaded) {
        if (looksLikeGarbage(loaded.rawText())) {
            throw new IllegalArgumentException(
                    "Extracted text from '%s' is unreadable/garbled. "
                            .formatted(loaded.fileName())
                            + "The PDF may be scanned or encrypted. OCR the document or re-export as text.");
        }
    }

    boolean looksLikeGarbage(String text) {
        String sample = (text == null ? "" : text).strip();
        int n = Math.min(sample.length(), 4000);
        if (n < 20) {
            return true;
        }
        sample = sample.substring(0, n);

        int spaces = 0;
        int asciiLetters = 0;
        int nonAscii = 0;
        for (int i = 0; i < sample.length(); i++) {
            char c = sample.charAt(i);
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                spaces++;
            }
            if (c <= 127 && Character.isLetter(c)) {
                asciiLetters++;
            }
            if (c > 127) {
                nonAscii++;
            }
        }
        if ((double) spaces / n < 0.05) {
            return true;
        }
        if ((double) asciiLetters / n < 0.45) {
            return true;
        }
        return (double) nonAscii / n > 0.25;
    }
}
