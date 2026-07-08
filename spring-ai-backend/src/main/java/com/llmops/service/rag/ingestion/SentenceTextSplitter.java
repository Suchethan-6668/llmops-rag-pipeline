package com.llmops.service.rag.ingestion;

import com.llmops.config.AppProperties;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.function.Function;
import java.util.regex.Pattern;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Component;

/**
 * Character-based sentence chunking aligned with LlamaIndex {@code SentenceSplitter}
 * ({@code backend/rag/ingestion/chunking.py}).
 */
@Component
public class SentenceTextSplitter implements Function<List<Document>, List<Document>> {

    private static final Pattern SENTENCE_BOUNDARY = Pattern.compile("(?<=[.!?])\\s+");

    private final int chunkSize;
    private final int chunkOverlap;

    public SentenceTextSplitter(AppProperties props) {
        this.chunkSize = Math.max(1, props.chunkSize());
        this.chunkOverlap = Math.max(0, props.chunkOverlap());
    }

    @Override
    public List<Document> apply(List<Document> documents) {
        List<Document> chunks = new ArrayList<>();
        for (Document document : documents) {
            String text = document.getText() == null ? "" : document.getText();
            if (text.isBlank()) {
                continue;
            }
            for (String piece : splitText(text)) {
                if (!piece.isBlank()) {
                    chunks.add(new Document(piece, new HashMap<>(document.getMetadata())));
                }
            }
        }
        return chunks;
    }

    List<String> splitText(String text) {
        String[] sentences = SENTENCE_BOUNDARY.split(text.strip());
        List<String> chunks = new ArrayList<>();
        StringBuilder current = new StringBuilder();

        for (String sentence : sentences) {
            String part = sentence.strip();
            if (part.isEmpty()) {
                continue;
            }
            if (current.isEmpty()) {
                current.append(part);
                continue;
            }
            int projected = current.length() + 1 + part.length();
            if (projected <= chunkSize) {
                current.append(' ').append(part);
            } else {
                chunks.add(current.toString());
                String overlap = tailOverlap(current.toString());
                current = new StringBuilder();
                if (!overlap.isEmpty()) {
                    current.append(overlap);
                    if (overlap.length() + 1 + part.length() <= chunkSize) {
                        current.append(' ').append(part);
                        continue;
                    }
                    chunks.add(current.toString());
                    current = new StringBuilder(part);
                } else {
                    current.append(part);
                }
            }
        }

        if (!current.isEmpty()) {
            chunks.add(current.toString());
        }

        if (chunks.isEmpty() && !text.isBlank()) {
            chunks.add(text.strip());
        }
        return chunks;
    }

    private String tailOverlap(String chunk) {
        if (chunkOverlap <= 0 || chunk.length() <= chunkOverlap) {
            return chunk;
        }
        return chunk.substring(chunk.length() - chunkOverlap);
    }
}
