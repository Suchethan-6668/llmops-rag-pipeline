package com.llmops.service.rag.query;

import com.llmops.service.rag.types.RagTypes.DocumentCatalogEntry;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Component;

@Component
@Slf4j
public class DocumentCatalogBuilder {

    public List<DocumentCatalogEntry> buildFromCatalog(List<Document> catalog) {
        Map<String, CatalogBucket> byFile = new LinkedHashMap<>();
        for (Document doc : catalog) {
            Map<String, Object> meta = doc.getMetadata();
            Object fileNameObj = meta.get("file_name");
            if (!(fileNameObj instanceof String fileName) || fileName.isBlank()) {
                continue;
            }
            CatalogBucket bucket = byFile.computeIfAbsent(fileName, k -> new CatalogBucket(fileName));
            Object title = meta.get("document_title");
            if (title instanceof String t && !t.isBlank()) {
                bucket.documentTitle = t;
            }
            Object fileType = meta.get("file_type");
            if (fileType instanceof String ft && !ft.isBlank()) {
                bucket.fileType = ft;
            }
            Object keywords = meta.get("keywords");
            if (keywords instanceof List<?> list) {
                list.stream().map(String::valueOf).filter(s -> !s.isBlank()).forEach(bucket.keywords::add);
            } else if (keywords instanceof String s && !s.isBlank()) {
                for (String kw : s.split(",")) {
                    if (!kw.isBlank()) {
                        bucket.keywords.add(kw.strip());
                    }
                }
            }
            Object section = meta.get("section_title");
            if (section instanceof String sec && !sec.isBlank()) {
                bucket.sectionTitles.add(sec.strip());
            }
        }

        return byFile.values().stream()
                .sorted(Comparator.comparing(b -> b.fileName))
                .map(b -> new DocumentCatalogEntry(
                        b.fileName,
                        b.documentTitle.isBlank() ? b.fileName : b.documentTitle,
                        b.keywords.stream().sorted().toList(),
                        b.fileType.isBlank() ? "unknown" : b.fileType,
                        b.sectionTitles.stream().sorted().toList()))
                .toList();
    }

    private static final class CatalogBucket {
        final String fileName;
        String documentTitle = "";
        String fileType = "";
        final Set<String> keywords = new LinkedHashSet<>();
        final Set<String> sectionTitles = new LinkedHashSet<>();

        CatalogBucket(String fileName) {
            this.fileName = fileName;
        }
    }
}
