package com.llmops.controller;

import com.llmops.config.AppProperties;
import com.llmops.dto.ApiDtos.DocumentMetadataResponse;
import com.llmops.dto.ApiDtos.DocumentResponse;
import com.llmops.dto.ApiDtos.DocumentsListResponse;
import com.llmops.dto.ApiDtos.UploadResponse;
import com.llmops.entity.DocumentEntity;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.repository.DocumentRepository;
import com.llmops.service.rag.IngestResult;
import com.llmops.service.rag.RagEngineService;
import com.llmops.util.CurrentUser;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/documents")
@RequiredArgsConstructor
@Slf4j
public class DocumentController {

    private final DocumentRepository documentRepository;
    private final RagEngineService ragEngine;
    private final AppProperties props;

    @GetMapping
    public DocumentsListResponse listDocuments() {
        UserEntity user = CurrentUser.require();
        List<DocumentEntity> docs = documentRepository.findByOwnerIdOrderByCreatedAtDesc(user.getId());
        int totalChunks = docs.stream().mapToInt(DocumentEntity::getChunkCount).sum();
        return new DocumentsListResponse(
                docs.size(), totalChunks, docs.stream().map(this::toDoc).toList());
    }

    @PostMapping(value = "/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public UploadResponse upload(
            @RequestPart("file") MultipartFile file,
            @RequestParam(value = "force", defaultValue = "false") boolean force) {
        UserEntity user = CurrentUser.require();
        String filename = validateUpload(file);
        String userId = user.getId().toString();
        Path uploadRoot = props.userUploadPath(userId).toAbsolutePath().normalize();
        Path dest = uploadRoot.resolve(filename).normalize();
        if (!dest.startsWith(uploadRoot)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "Invalid upload path.");
        }

        try {
            file.transferTo(dest);
        } catch (Exception ex) {
            log.error("Failed to save uploaded file", ex);
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "Could not save uploaded file.");
        }

        try {
            long size = Files.size(dest);
            if (size == 0) {
                Files.deleteIfExists(dest);
                throw new ApiException(HttpStatus.BAD_REQUEST, "Uploaded file is empty.");
            }
            if (size > props.maxUploadBytes()) {
                Files.deleteIfExists(dest);
                throw new ApiException(
                        HttpStatus.BAD_REQUEST,
                        "File exceeds maximum size of " + props.maxUploadBytes() + " bytes.");
            }

            String collection = props.userChromaCollection(userId);
            log.info("Indexing '{}' for user {}…", filename, userId);
            IngestResult result = ragEngine.ingestFile(dest.toString(), userId, force);

            if ("duplicate".equals(result.status()) && !result.indexed()) {
                Files.deleteIfExists(dest);
                return new UploadResponse(
                        "duplicate", null, result.filename(), 0, result.duplicateOf());
            }

            DocumentEntity doc = documentRepository
                    .findByOwnerIdAndFilename(user.getId(), filename)
                    .orElse(null);

            if ("unchanged".equals(result.status()) && doc != null) {
                return new UploadResponse("unchanged", doc.getId().toString(), result.filename(), 0, List.of());
            }

            if (doc == null) {
                doc = new DocumentEntity();
                doc.setOwner(user);
                doc.setFilename(filename);
                doc.setStoragePath(dest.toString());
                doc.setChromaCollection(collection);
                doc.setChunkCount(result.chunksAdded());
                doc.setDocumentMetadata(result.documentMetadata());
            } else {
                doc.setChunkCount(result.chunksAdded());
                doc.setStoragePath(dest.toString());
                if (result.documentMetadata() != null) {
                    doc.setDocumentMetadata(result.documentMetadata());
                }
            }
            documentRepository.save(doc);

            return new UploadResponse(
                    result.status(),
                    doc.getId().toString(),
                    result.filename(),
                    result.chunksAdded(),
                    result.duplicateOf());
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            try {
                Files.deleteIfExists(dest);
            } catch (Exception ignored) {
                // ignore
            }
            log.error("Failed to index uploaded file", ex);
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "Indexing failed.");
        }
    }

    @DeleteMapping("/{documentId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteDocument(@PathVariable UUID documentId) {
        UserEntity user = CurrentUser.require();
        DocumentEntity doc = documentRepository
                .findByIdAndOwnerId(documentId, user.getId())
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "Document not found"));

        try {
            ragEngine.deleteDocument(doc.getFilename(), user.getId().toString());
        } catch (Exception ex) {
            log.error("Could not remove vectors for {}", doc.getFilename(), ex);
            throw new ApiException(
                    HttpStatus.INTERNAL_SERVER_ERROR,
                    "Could not remove document from the vector index. Try again.");
        }
        try {
            Path storage = Path.of(doc.getStoragePath()).toAbsolutePath().normalize();
            Path uploadRoot = props.uploadPath().toAbsolutePath().normalize();
            if (storage.startsWith(uploadRoot)) {
                Files.deleteIfExists(storage);
            } else {
                log.warn("Refusing to delete file outside upload root: {}", storage);
            }
        } catch (Exception ex) {
            log.warn("Could not delete file {}: {}", doc.getStoragePath(), ex.getMessage());
        }
        documentRepository.delete(doc);
    }

    private String validateUpload(MultipartFile file) {
        String original = file.getOriginalFilename();
        if (original == null || original.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "Uploaded file has no filename.");
        }
        String filename = Path.of(original).getFileName().toString();
        String suffix = "";
        int dot = filename.lastIndexOf('.');
        if (dot >= 0) {
            suffix = filename.substring(dot).toLowerCase(Locale.ROOT);
        }
        if (!props.allowedExtensions().contains(suffix)) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    "Unsupported file type '" + suffix + "'. Allowed: " + props.allowedExtensions());
        }
        return filename;
    }

    @SuppressWarnings("unchecked")
    private DocumentResponse toDoc(DocumentEntity doc) {
        DocumentMetadataResponse metadata = null;
        Map<String, Object> metaRaw = doc.getDocumentMetadata();
        if (metaRaw != null && !metaRaw.isEmpty()) {
            Object keywordsObj = metaRaw.get("keywords");
            List<String> keywords = keywordsObj instanceof List<?> list
                    ? list.stream().map(String::valueOf).toList()
                    : List.of();
            metadata = new DocumentMetadataResponse(
                    metaRaw.get("document_title") != null ? String.valueOf(metaRaw.get("document_title")) : null,
                    metaRaw.get("summary") != null ? String.valueOf(metaRaw.get("summary")) : null,
                    keywords,
                    metaRaw.get("file_type") != null ? String.valueOf(metaRaw.get("file_type")) : null,
                    metaRaw.get("page_count") instanceof Number n ? n.intValue() : null,
                    metaRaw.get("word_count") instanceof Number n ? n.intValue() : null);
        }
        return new DocumentResponse(
                doc.getId().toString(),
                doc.getFilename(),
                doc.getChunkCount(),
                doc.getCreatedAt().toString(),
                metadata);
    }
}
