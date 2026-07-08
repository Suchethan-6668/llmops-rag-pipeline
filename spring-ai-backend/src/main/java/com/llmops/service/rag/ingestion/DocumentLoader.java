package com.llmops.service.rag.ingestion;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import lombok.extern.slf4j.Slf4j;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.springframework.ai.document.Document;
import org.springframework.ai.reader.pdf.PagePdfDocumentReader;
import org.springframework.core.io.FileSystemResource;
import org.springframework.stereotype.Component;

/** Step 1: load PDF, TXT, and Markdown into normalized pages. */
@Component
@Slf4j
public class DocumentLoader {

    private static final Map<String, String> MIME_BY_SUFFIX =
            Map.of(".pdf", "application/pdf", ".txt", "text/plain", ".md", "text/markdown");

    public String computeContentHash(Path path) {
        try (InputStream in = Files.newInputStream(path)) {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) {
                md.update(buf, 0, n);
            }
            return HexFormat.of().formatHex(md.digest());
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to hash file: " + path, ex);
        }
    }

    public LoadedDocument load(Path path, String contentHash) throws IOException {
        Path resolved = path.toAbsolutePath().normalize();
        if (!Files.exists(resolved)) {
            throw new IllegalArgumentException("File to ingest does not exist: " + resolved);
        }

        String suffix = resolved.getFileName().toString().toLowerCase(Locale.ROOT);
        int dot = suffix.lastIndexOf('.');
        String ext = dot >= 0 ? suffix.substring(dot) : "";
        String fileType = ext.isBlank() ? "unknown" : ext.substring(1);
        String mimeType = MIME_BY_SUFFIX.getOrDefault(ext, "application/octet-stream");
        String digest = contentHash != null ? contentHash : computeContentHash(resolved);
        long fileSize = Files.size(resolved);

        List<LoadedPage> pages =
                switch (ext) {
                    case ".pdf" -> loadPdf(resolved);
                    case ".md" -> loadMarkdown(resolved);
                    case ".txt" -> loadText(resolved);
                    default -> throw new IllegalArgumentException(
                            "Unsupported file type for ingestion: " + ext + " (allowed: .pdf, .txt, .md)");
                };

        if (pages.isEmpty()) {
            throw new IllegalStateException("No extractable content found in " + resolved.getFileName());
        }

        String rawText = normalizeExtractedText(
                String.join("\n\n", pages.stream().map(LoadedPage::text).toList()));
        return new LoadedDocument(
                resolved.getFileName().toString(),
                resolved.toString(),
                fileType,
                mimeType,
                fileSize,
                digest,
                pages,
                rawText);
    }

    public List<Document> toSpringDocuments(LoadedDocument loaded) {
        List<Document> docs = new ArrayList<>();
        for (LoadedPage page : loaded.pages()) {
            Map<String, Object> meta = new java.util.LinkedHashMap<>();
            meta.put("file_name", loaded.fileName());
            meta.put("file_type", loaded.fileType());
            meta.put("page_label", page.pageLabel());
            if (page.sectionTitle() != null && !page.sectionTitle().isBlank()) {
                meta.put("section_title", page.sectionTitle());
            }
            meta.putAll(page.metadata());
            docs.add(new Document(page.text(), meta));
        }
        return docs;
    }

    private List<LoadedPage> loadPdf(Path path) throws IOException {
        List<LoadedPage> loaded = loadPdfWithPdfBox(path);
        if (!loaded.isEmpty()) {
            return loaded;
        }
        log.warn("PDFBox returned no text for '{}'; falling back to PagePdfDocumentReader.", path.getFileName());
        return loadPdfWithSpringReader(path);
    }

    /** PDFBox stripper — closer to Python PyMuPDF than PagePdfDocumentReader for designed resumes. */
    private List<LoadedPage> loadPdfWithPdfBox(Path path) throws IOException {
        List<LoadedPage> loaded = new ArrayList<>();
        try (PDDocument doc = Loader.loadPDF(path.toFile())) {
            PDFTextStripper stripper = new PDFTextStripper();
            stripper.setSortByPosition(true);
            int pageCount = doc.getNumberOfPages();
            for (int page = 1; page <= pageCount; page++) {
                stripper.setStartPage(page);
                stripper.setEndPage(page);
                String text = stripper.getText(doc).trim();
                if (!text.isBlank()) {
                    loaded.add(new LoadedPage(normalizeExtractedText(text), String.valueOf(page)));
                }
            }
        }
        return loaded;
    }

    private List<LoadedPage> loadPdfWithSpringReader(Path path) {
        List<Document> pages = new PagePdfDocumentReader(new FileSystemResource(path)).get();
        List<LoadedPage> loaded = new ArrayList<>();
        for (int i = 0; i < pages.size(); i++) {
            String text = pages.get(i).getText();
            if (text == null || text.isBlank()) {
                continue;
            }
            Object label = pages.get(i).getMetadata().getOrDefault("page_number", i + 1);
            loaded.add(new LoadedPage(normalizeExtractedText(text), String.valueOf(label)));
        }
        return loaded;
    }

    /** Collapse layout padding spaces so validation heuristics match Python/PyMuPDF output. */
    static String normalizeExtractedText(String text) {
        return text.replaceAll("[ \\t\\f\\r]+", " ").replaceAll("\\n{3,}", "\n\n").strip();
    }

    private List<LoadedPage> loadText(Path path) throws IOException {
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        if (raw.isBlank()) {
            return List.of();
        }
        return List.of(new LoadedPage(raw, "1"));
    }

    private List<LoadedPage> loadMarkdown(Path path) throws IOException {
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        if (raw.isBlank()) {
            return List.of();
        }

        List<LoadedPage> pages = new ArrayList<>();
        String currentTitle = null;
        List<String> currentLines = new ArrayList<>();

        for (String line : raw.split("\\R")) {
            if (line.startsWith("# ") && !line.startsWith("##")) {
                if (!currentLines.isEmpty()) {
                    pages.add(buildMarkdownPage(pages.size() + 1, currentTitle, currentLines));
                    currentLines = new ArrayList<>();
                }
                currentTitle = line.substring(2).strip();
                if (currentTitle.isBlank()) {
                    currentTitle = null;
                }
            } else {
                currentLines.add(line);
            }
        }
        if (!currentLines.isEmpty()) {
            pages.add(buildMarkdownPage(pages.size() + 1, currentTitle, currentLines));
        }

        if (pages.isEmpty()) {
            return List.of(new LoadedPage(raw.strip(), "1"));
        }
        return pages;
    }

    private LoadedPage buildMarkdownPage(int pageNum, String title, List<String> lines) {
        String body = String.join("\n", lines).strip();
        return new LoadedPage(body, String.valueOf(pageNum), title);
    }
}
