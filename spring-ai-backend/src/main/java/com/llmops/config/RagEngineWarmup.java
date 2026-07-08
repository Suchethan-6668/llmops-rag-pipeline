package com.llmops.config;

import com.llmops.instrumentation.PhoenixInstrumentation;
import com.llmops.service.rag.RagEngineService;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@RequiredArgsConstructor
@Slf4j
public class RagEngineWarmup {

    private final AppProperties props;
    private final PhoenixInstrumentation phoenixInstrumentation;

    @Value("${spring.ai.google.genai.api-key:}")
    private String googleApiKey;

    @Bean
    ApplicationRunner ragWarmup(RagEngineService ragEngine) {
        return args -> {
            props.dataPath().toFile().mkdirs();
            props.uploadPath().toFile().mkdirs();
            props.chromaPath().toFile().mkdirs();
            phoenixInstrumentation.ensureTracing();
            try {
                validateCredentials();
                ragEngine.warmup();
                log.info("RAG engine ready.");
            } catch (Exception ex) {
                log.warn("RAG engine deferred until first use: {}", ex.getMessage());
            }
        };
    }

    private void validateCredentials() {
        Set<String> placeholders = Set.of("your-google-gemini-api-key-here", "your_gemini_api_key_here");
        String key = googleApiKey == null ? "" : googleApiKey.strip();
        if (key.isBlank() || placeholders.contains(key.toLowerCase())) {
            throw new IllegalStateException("GEMINI_API_KEY (or GOOGLE_API_KEY) is not set in .env.");
        }
    }
}
