package com.llmops.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.Map;
import java.util.UUID;

public final class ApiDtos {
    private ApiDtos() {}

    public record ThreadCreate(@Size(max = 200) String title) {
        public ThreadCreate {
            if (title == null || title.isBlank()) {
                title = "New chat";
            }
        }
    }

    public record ThreadUpdate(@NotBlank @Size(max = 200) String title) {}

    public record ThreadResponse(String id, String title, String createdAt, String updatedAt) {}

    public record MessageResponse(
            String id, String role, String content, List<String> contexts, String createdAt) {}

    public record MessageCreate(
            @NotBlank String content,
            @Min(1) @Max(50) Integer topK,
            Boolean useHistory,
            @Size(max = 50) List<UUID> documentIds) {}

    public record MessageCreateResponse(
            MessageResponse userMessage,
            MessageResponse assistantMessage,
            String answer,
            List<String> contexts,
            int sourceCount,
            Map<String, Object> queryTrace,
            Map<String, Object> validation) {}

    public record DocumentMetadataResponse(
            String documentTitle,
            String summary,
            List<String> keywords,
            String fileType,
            Integer pageCount,
            Integer wordCount) {}

    public record DocumentResponse(
            String id,
            String filename,
            int chunkCount,
            String createdAt,
            DocumentMetadataResponse metadata) {}

    public record DocumentsListResponse(int count, int totalChunks, List<DocumentResponse> documents) {}

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record HealthResponse(
            String status, String backendUrl, String phoenixUiUrl, Map<String, Object> index) {}

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record UploadResponse(
            String status,
            String id,
            String filename,
            int chunksAdded,
            List<String> duplicateOf) {}
}
