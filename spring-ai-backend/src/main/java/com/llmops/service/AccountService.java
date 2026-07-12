package com.llmops.service;

import com.llmops.config.AppProperties;
import com.llmops.entity.DocumentEntity;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.repository.DocumentRepository;
import com.llmops.repository.UserRepository;
import com.llmops.service.rag.RagEngineService;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.client.RestClient;

@Service
@RequiredArgsConstructor
@Slf4j
public class AccountService {

    private final AppProperties props;
    private final UserRepository userRepository;
    private final DocumentRepository documentRepository;
    private final RagEngineService ragEngine;
    private final RestClient.Builder restClientBuilder;

    /**
     * Soft-deletes the local account ({@code is_active=false}) so a still-valid JWT cannot
     * resurrect the user, then removes Supabase auth + vectors + files.
     */
    @Transactional
    public void deleteAccount(UserEntity currentUser) {
        if (!props.authEnabled()) {
            throw new ApiException(
                    HttpStatus.FORBIDDEN,
                    "Account deletion is only available when authentication is enabled.");
        }
        if (currentUser.getSupabaseUserId() == null || currentUser.getSupabaseUserId().isBlank()) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST, "This account is not linked to Supabase auth.");
        }
        if (!currentUser.isActive()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "This account is already deleted.");
        }

        String userIdStr = currentUser.getId().toString();
        String supabaseUserId = currentUser.getSupabaseUserId();
        List<DocumentEntity> docs =
                documentRepository.findByOwnerIdOrderByCreatedAtDesc(currentUser.getId());
        List<Path> paths = docs.stream().map(d -> Path.of(d.getStoragePath())).toList();
        Path uploadDir = props.uploadPath().resolve(userIdStr);

        // Soft-delete first so concurrent JWT requests see inactive immediately.
        currentUser.setActive(false);
        currentUser.setEmail("deleted-" + currentUser.getId() + "@deleted.local");
        currentUser.setDisplayName("Deleted User");
        userRepository.save(currentUser);

        // Remove owned documents/threads via cascade by clearing collections then flushing,
        // while keeping the soft-deleted user row (supabase id retained for reject-on-login).
        documentRepository.deleteAll(docs);
        if (currentUser.getThreads() != null) {
            currentUser.getThreads().clear();
        }
        if (currentUser.getDocuments() != null) {
            currentUser.getDocuments().clear();
        }
        userRepository.save(currentUser);

        deleteSupabaseAuthUser(supabaseUserId);

        for (Path path : paths) {
            try {
                Files.deleteIfExists(path);
            } catch (Exception ex) {
                log.warn("Failed to delete {}: {}", path, ex.getMessage());
            }
        }
        if (Files.exists(uploadDir)) {
            try (Stream<Path> walk = Files.walk(uploadDir)) {
                walk.sorted(Comparator.reverseOrder()).forEach(p -> {
                    try {
                        Files.deleteIfExists(p);
                    } catch (Exception ignored) {
                        // ignore
                    }
                });
            } catch (Exception ex) {
                log.warn("Failed to remove upload dir {}: {}", uploadDir, ex.getMessage());
            }
        }

        try {
            ragEngine.purgeUser(userIdStr);
        } catch (Exception ex) {
            log.error("Failed to purge vector index for user {}", userIdStr, ex);
            throw new ApiException(
                    HttpStatus.INTERNAL_SERVER_ERROR,
                    "Account deactivated but vector cleanup failed. Contact support.");
        }
        log.info("Soft-deleted account for user {} (supabase={})", userIdStr, supabaseUserId);
    }

    private void deleteSupabaseAuthUser(String supabaseUserId) {
        String baseUrl =
                props.supabaseUrl() == null ? "" : props.supabaseUrl().trim().replaceAll("/$", "");
        String serviceKey = props.supabaseServiceRoleKey() == null
                ? ""
                : props.supabaseServiceRoleKey().trim();
        if (baseUrl.isBlank() || serviceKey.isBlank()) {
            throw new ApiException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "Account deletion is not configured. Set SUPABASE_URL and "
                            + "SUPABASE_SERVICE_ROLE_KEY on the server.");
        }
        try {
            restClientBuilder
                    .build()
                    .delete()
                    .uri(baseUrl + "/auth/v1/admin/users/" + supabaseUserId)
                    .header("Authorization", "Bearer " + serviceKey)
                    .header("apikey", serviceKey)
                    .accept(MediaType.APPLICATION_JSON)
                    .retrieve()
                    .toBodilessEntity();
        } catch (Exception ex) {
            log.error("Supabase admin delete failed for user {}", supabaseUserId, ex);
            throw new ApiException(
                    HttpStatus.BAD_GATEWAY, "Could not reach Supabase to delete the auth account.");
        }
    }
}
