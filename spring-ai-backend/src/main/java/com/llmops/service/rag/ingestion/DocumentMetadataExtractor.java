package com.llmops.service.rag.ingestion;

import com.llmops.config.AppProperties;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/** Step 2: extract document-level metadata for routing and PostgreSQL. */
@Component
@RequiredArgsConstructor
public class DocumentMetadataExtractor {

    private static final Set<String> STOPWORDS = Set.of(
            "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", "is",
            "was", "are", "were", "been", "be", "have", "has", "had", "do", "does", "did", "will", "would", "could",
            "should", "may", "might", "must", "can", "this", "that", "these", "those", "it", "its", "they", "them",
            "their", "we", "our", "you", "your", "he", "she", "his", "her");

    private static final Pattern WORD_RE = Pattern.compile("[a-zA-Z]{3,}");

    private final AppProperties props;

    public DocumentMetadata extract(LoadedDocument loaded) {
        String title = extractTitle(loaded);
        List<String> keywords = extractKeywords(loaded.rawText(), 12);
        String summary = extractiveSummary(loaded.rawText());
        return new DocumentMetadata(
                loaded.fileName(),
                loaded.fileType(),
                loaded.mimeType(),
                loaded.fileSizeBytes(),
                loaded.contentHash(),
                loaded.pageCount(),
                loaded.charCount(),
                loaded.wordCount(),
                title,
                summary,
                keywords,
                detectLanguageHint(loaded.rawText()),
                Instant.now().toString());
    }

    private String extractTitle(LoadedDocument loaded) {
        for (LoadedPage page : loaded.pages()) {
            if (page.sectionTitle() != null && !page.sectionTitle().isBlank()) {
                return page.sectionTitle();
            }
        }
        String firstLine = loaded.rawText().split("\\R", 2)[0].strip();
        if (firstLine.startsWith("#")) {
            return firstLine.replaceFirst("^#+\\s*", "").strip();
        }
        if (firstLine.length() >= 3 && firstLine.length() <= 120) {
            return firstLine;
        }
        return humanizeFilename(loaded.fileName());
    }

    private String humanizeFilename(String fileName) {
        String stem = fileName.contains(".") ? fileName.substring(0, fileName.lastIndexOf('.')) : fileName;
        String cleaned = stem.replaceAll("[_\\-]+", " ").strip();
        if (cleaned.isBlank()) {
            return fileName;
        }
        return cleaned.substring(0, 1).toUpperCase(Locale.ROOT) + cleaned.substring(1);
    }

    private List<String> extractKeywords(String text, int limit) {
        Map<String, Integer> freq = new HashMap<>();
        var matcher = WORD_RE.matcher(text.toLowerCase(Locale.ROOT));
        while (matcher.find()) {
            String word = matcher.group();
            if (STOPWORDS.contains(word) || word.length() < 4) {
                continue;
            }
            freq.merge(word, 1, Integer::sum);
        }
        return freq.entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue().reversed()
                        .thenComparing(Map.Entry::getKey))
                .limit(limit)
                .map(Map.Entry::getKey)
                .toList();
    }

    private String extractiveSummary(String text) {
        int limit = Math.max(100, props.ingestionSummaryMaxChars());
        String[] paragraphs = text.split("\\n\\n+");
        List<String> nonEmpty = new ArrayList<>();
        for (String p : paragraphs) {
            if (!p.strip().isBlank()) {
                nonEmpty.add(p.strip());
            }
        }
        if (nonEmpty.isEmpty()) {
            return text.length() > limit ? text.substring(0, limit).strip() : text.strip();
        }
        String summary = nonEmpty.getFirst();
        if (summary.length() < limit && nonEmpty.size() > 1) {
            summary = summary + " " + nonEmpty.get(1);
        }
        return summary.length() > limit ? summary.substring(0, limit).strip() : summary.strip();
    }

    private String detectLanguageHint(String text) {
        String sample = text.length() > 2000 ? text.substring(0, 2000) : text;
        int asciiLetters = 0;
        int totalAlpha = 0;
        for (int i = 0; i < sample.length(); i++) {
            char c = sample.charAt(i);
            if (Character.isLetter(c)) {
                totalAlpha++;
                if (c <= 127) {
                    asciiLetters++;
                }
            }
        }
        if (totalAlpha == 0) {
            return "unknown";
        }
        return (double) asciiLetters / totalAlpha > 0.85 ? "en" : "mixed";
    }
}
