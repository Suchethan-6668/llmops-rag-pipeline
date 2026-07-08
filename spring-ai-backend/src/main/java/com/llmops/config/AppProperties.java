package com.llmops.config;

import java.nio.file.Path;
import java.util.Arrays;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "llmops")
public record AppProperties(
        String backendUrl,
        String phoenixUiUrl,
        String phoenixCollectorEndpoint,
        String phoenixProjectName,
        boolean phoenixLaunchLocal,
        boolean databaseSslVerify,
        String dataDir,
        String uploadDir,
        String chromaDir,
        String vectorStoreType,
        String chromaHost,
        int chromaPort,
        int chunkSize,
        int chunkOverlap,
        int topKRetrieval,
        int chatHistoryLimit,
        long maxUploadBytes,
        String allowedUploadExtensions,
        boolean authRequired,
        String defaultUserEmail,
        String defaultUserDisplayName,
        String supabaseUrl,
        String supabaseJwtSecret,
        String supabaseServiceRoleKey,
        int ingestionSummaryMaxChars,
        int embedBatchSize,
        double embedBatchDelaySeconds,
        int embedMaxRetries,
        double embedRetryBaseDelaySeconds,
        double embedRetryMaxDelaySeconds,
        boolean queryPipelineEnabled,
        boolean queryUseLlmUnderstanding,
        boolean queryUseHyde,
        int queryMultiQueryCount,
        boolean queryRoutingEnabled,
        double queryRoutingMinScore,
        int queryRoutingMaxDocuments,
        boolean hybridRetrievalEnabled,
        int hybridRrfK,
        int hybridCandidateMultiplier,
        boolean rerankEnabled,
        String rerankModel,
        int rerankMaxLength,
        boolean generationPipelineEnabled,
        boolean contextCompressionEnabled,
        int contextMaxChars,
        double contextDedupeThreshold,
        boolean validationEnabled,
        double validationMinFaithfulness,
        double validationMinRelevance,
        boolean validationUseLlm,
        String validationFailAction
) {
    public Path dataPath() {
        return Path.of(dataDir).toAbsolutePath().normalize();
    }

    public Path uploadPath() {
        return Path.of(uploadDir).toAbsolutePath().normalize();
    }

    public Path chromaPath() {
        return Path.of(chromaDir).toAbsolutePath().normalize();
    }

    public Path userUploadPath(String userId) {
        Path path = uploadPath().resolve(userId);
        path.toFile().mkdirs();
        return path;
    }

    public String userChromaCollection(String userId) {
        return "user_" + userId;
    }

    public boolean useChromaVectorStore() {
        if (vectorStoreType == null || vectorStoreType.isBlank()) {
            return true;
        }
        return "chroma".equalsIgnoreCase(vectorStoreType);
    }

    public String chromaBaseUrl() {
        return "http://" + chromaHost + ":" + chromaPort;
    }

    public Set<String> allowedExtensions() {
        return Arrays.stream(allowedUploadExtensions.split(","))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .map(s -> s.toLowerCase(Locale.ROOT))
                .collect(Collectors.toSet());
    }

    public boolean authEnabled() {
        if (!authRequired) {
            return false;
        }
        return (supabaseUrl != null && !supabaseUrl.isBlank())
                || (supabaseJwtSecret != null && !supabaseJwtSecret.isBlank());
    }
}
