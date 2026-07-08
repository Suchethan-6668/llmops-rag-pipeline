package com.llmops.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.ai.chroma.vectorstore.ChromaApi;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.client.RestClient;

@Configuration
public class VectorStoreConfig {

    /**
     * Per-user {@link org.springframework.ai.chroma.vectorstore.ChromaVectorStore} instances are
     * created in {@link com.llmops.service.rag.UserVectorStoreRegistry}; we only need the API client.
     */
    @Bean
    @ConditionalOnProperty(name = "llmops.vector-store-type", havingValue = "chroma", matchIfMissing = true)
    ChromaApi chromaApi(AppProperties props, RestClient.Builder restClientBuilder, ObjectMapper objectMapper) {
        return new ChromaApi(props.chromaBaseUrl(), restClientBuilder, objectMapper);
    }
}
