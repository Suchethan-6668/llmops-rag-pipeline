package com.llmops.config;

import java.net.HttpURLConnection;
import java.net.URI;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

/** Fail loud when Chroma mode is enabled but the server is unreachable. */
@Component
@RequiredArgsConstructor
@Slf4j
public class ChromaStartupValidator implements ApplicationRunner {

    private final AppProperties props;

    @Override
    public void run(ApplicationArguments args) {
        if (!props.useChromaVectorStore()) {
            return;
        }
        if (isReachable(props.chromaBaseUrl())) {
            log.info("ChromaDB reachable at {} (vector store type: chroma).", props.chromaBaseUrl());
            return;
        }
        String guidance =
                """
                ChromaDB is not reachable at %s. Start a server, for example:
                  docker run -d --name llmops-chroma -p %d:8000 \\
                    -v "$(pwd)/data/chroma:/chroma/chroma" \\
                    ghcr.io/chroma-core/chroma:latest
                Or set VECTOR_STORE_TYPE=simple to use the file-backed fallback index.
                """
                        .formatted(props.chromaBaseUrl(), props.chromaPort());
        if (props.chromaRequireAvailable()) {
            throw new IllegalStateException(guidance.strip());
        }
        log.warn(guidance);
    }

    private boolean isReachable(String baseUrl) {
        try {
            URI uri = URI.create(baseUrl.endsWith("/") ? baseUrl + "api/v2/heartbeat" : baseUrl + "/api/v2/heartbeat");
            HttpURLConnection connection = (HttpURLConnection) uri.toURL().openConnection();
            connection.setConnectTimeout(1500);
            connection.setReadTimeout(1500);
            connection.setRequestMethod("GET");
            int code = connection.getResponseCode();
            return code >= 200 && code < 500;
        } catch (Exception ex) {
            return false;
        }
    }
}
