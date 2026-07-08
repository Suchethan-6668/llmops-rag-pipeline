package com.llmops.service.rag.util;

import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.springframework.ai.document.Document;

public final class RagTextUtils {

    private static final Pattern TOKEN_RE = Pattern.compile("[a-z0-9]+");
    private static final Pattern SENTENCE_RE = Pattern.compile("(?<=[.!?])\\s+");

    private RagTextUtils() {}

    public static Set<String> tokenize(String text) {
        return TOKEN_RE.matcher(text.toLowerCase(Locale.ROOT)).results()
                .map(m -> m.group())
                .collect(Collectors.toSet());
    }

    public static List<String> tokenizeList(String text) {
        return TOKEN_RE.matcher(text.toLowerCase(Locale.ROOT)).results()
                .map(m -> m.group())
                .toList();
    }

    public static double jaccard(Set<String> a, Set<String> b) {
        if (a.isEmpty() || b.isEmpty()) {
            return 0.0;
        }
        long intersection = a.stream().filter(b::contains).count();
        long union = a.size() + b.size() - intersection;
        return union == 0 ? 0.0 : (double) intersection / union;
    }

    public static List<String> splitSentences(String text) {
        return SENTENCE_RE.splitAsStream(text.trim())
                .map(String::trim)
                .filter(s -> !s.isBlank())
                .toList();
    }

    public static boolean matchesMetadataFilter(
            Map<String, Object> metadata,
            Set<String> filenames,
            Set<String> sections) {
        if (filenames != null && !filenames.isEmpty()) {
            Object name = metadata.get("file_name");
            if (!(name instanceof String fileName) || !filenames.contains(fileName)) {
                return false;
            }
        }
        if (sections != null && !sections.isEmpty()) {
            Object section = metadata.get("section_title");
            if (!(section instanceof String sectionTitle) || !sections.contains(sectionTitle)) {
                return false;
            }
        }
        return true;
    }

    public static String metadataString(Document doc, String key) {
        Object value = doc.getMetadata().get(key);
        return value == null ? "" : String.valueOf(value);
    }

    public static String buildFilenameFilter(List<String> filenames) {
        if (filenames == null || filenames.isEmpty()) {
            return null;
        }
        return filenames.stream()
                .map(n -> "file_name == '" + n.replace("'", "\\'") + "'")
                .collect(Collectors.joining(" || "));
    }
}
