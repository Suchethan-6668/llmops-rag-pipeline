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
        /** Comma-separated browser origins allowed for CORS (never use * with credentials). */
        String corsAllowedOrigins,
        /** When false, Swagger UI and OpenAPI docs require authentication. */
        boolean swaggerPublic,
        /** When true, trust X-Forwarded-For for rate limiting (only behind a trusted proxy). */
        boolean trustForwardedHeaders,
        /**
         * When vector-store-type=chroma, refuse startup / refuse silent SimpleVectorStore fallback
         * if Chroma is unreachable.
         */
        boolean chromaRequireAvailable,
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

    /**
     * Auth is on iff {@code AUTH_REQUIRED=true}. Misconfiguration (auth required but no Supabase
     * credentials) must fail at startup via {@link AuthConfigValidator} — never silently disable.
     */
    public boolean authEnabled() {
        return authRequired;
    }

    public boolean hasSupabaseAuthConfig() {
        return (supabaseUrl != null && !supabaseUrl.isBlank())
                || (supabaseJwtSecret != null && !supabaseJwtSecret.isBlank());
    }

    public String expectedJwtIssuer() {
        if (supabaseUrl == null || supabaseUrl.isBlank()) {
            return null;
        }
        return supabaseUrl.replaceAll("/$", "") + "/auth/v1";
    }

    public java.util.List<String> corsOriginList() {
        if (corsAllowedOrigins == null || corsAllowedOrigins.isBlank()) {
            return java.util.List.of("http://localhost:5173", "http://localhost:3000");
        }
        return Arrays.stream(corsAllowedOrigins.split(","))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .toList();
    }
}
