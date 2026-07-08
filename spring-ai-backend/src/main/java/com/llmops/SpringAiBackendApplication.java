package com.llmops;

import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import com.llmops.util.DotenvLoader;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.scheduling.annotation.EnableAsync;

@SpringBootApplication(
        excludeName = {
            "org.springframework.ai.vectorstore.chroma.autoconfigure.ChromaVectorStoreAutoConfiguration"
        })
@ConfigurationPropertiesScan
@EnableAsync
public class SpringAiBackendApplication {

    public static void main(String[] args) {
        DotenvLoader.load();
        normalizeDatabaseUrlEnv();
        SpringApplication.run(SpringAiBackendApplication.class, args);
    }

    /**
     * Convert Python {@code postgresql+asyncpg://...} DATABASE_URL into a JDBC URL + username/password
     * so Spring Boot's DataSource auto-config works without a custom bean.
     */
    static void normalizeDatabaseUrlEnv() {
        String raw = firstNonBlank(System.getenv("DATABASE_URL"), System.getProperty("DATABASE_URL"));
        if (raw == null || raw.isBlank()) {
            return;
        }
        if (raw.startsWith("jdbc:")) {
            System.setProperty("spring.datasource.url", raw);
            return;
        }
        String normalized = raw.trim()
                .replace("postgresql+asyncpg://", "postgresql://")
                .replace("postgres+asyncpg://", "postgresql://");
        if (normalized.startsWith("postgres://")) {
            normalized = "postgresql://" + normalized.substring("postgres://".length());
        }
        if (!normalized.startsWith("postgresql://")) {
            return;
        }
        try {
            URI uri = URI.create(normalized);
            String userInfo = uri.getUserInfo();
            if (userInfo != null) {
                String[] parts = userInfo.split(":", 2);
                System.setProperty(
                        "spring.datasource.username",
                        URLDecoder.decode(parts[0], StandardCharsets.UTF_8));
                if (parts.length > 1) {
                    System.setProperty(
                            "spring.datasource.password",
                            URLDecoder.decode(parts[1], StandardCharsets.UTF_8));
                }
            }
            String host = uri.getHost();
            int port = uri.getPort() > 0 ? uri.getPort() : 5432;
            String path = uri.getPath() == null || uri.getPath().isBlank() ? "/postgres" : uri.getPath();
            Map<String, String> params = new LinkedHashMap<>();
            if (uri.getRawQuery() != null) {
                for (String pair : uri.getRawQuery().split("&")) {
                    String[] kv = pair.split("=", 2);
                    if (kv.length == 2 && !"sslmode".equalsIgnoreCase(kv[0])) {
                        params.put(kv[0], kv[1]);
                    }
                }
            }
            StringBuilder jdbc = new StringBuilder("jdbc:postgresql://")
                    .append(host)
                    .append(':')
                    .append(port)
                    .append(path);
            if (!params.isEmpty()) {
                jdbc.append('?');
                boolean first = true;
                for (var e : params.entrySet()) {
                    if (!first) {
                        jdbc.append('&');
                    }
                    jdbc.append(e.getKey()).append('=').append(e.getValue());
                    first = false;
                }
            }
            System.setProperty("spring.datasource.url", jdbc.toString());
        } catch (IllegalArgumentException ignored) {
            // leave defaults
        }
    }

    private static String firstNonBlank(String... values) {
        for (String value : values) {
            if (value != null && !value.isBlank()) {
                return value;
            }
        }
        return null;
    }
}
