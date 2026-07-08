package com.llmops.controller;

import com.llmops.config.AppProperties;
import com.llmops.config.DatabaseConfig;
import com.llmops.dto.ApiDtos.HealthResponse;
import com.llmops.instrumentation.RagTracingService;
import com.llmops.service.rag.RagEngineService;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class HealthController {

    private final AppProperties props;
    private final DataSource dataSource;
    private final RagEngineService ragEngine;
    private final RagTracingService ragTracing;

    @Value("${spring.datasource.url:}")
    private String datasourceUrl;

    @GetMapping("/")
    public Map<String, String> root() {
        return Map.of(
                "service", "LLMOps RAG API",
                "version", "2.0.0",
                "docs", "/docs",
                "health", "/health");
    }

    @GetMapping("/health")
    public HealthResponse health() {
        Map<String, Object> db = databaseHealth();
        Map<String, Object> index = new LinkedHashMap<>();
        try {
            index.putAll(ragEngine.globalStatus());
            index.put("phoenix", ragTracing.tracingStatus());
            index.put("database", db);
        } catch (Exception ex) {
            index.put("error", ex.getMessage());
            index.put("phoenix", ragTracing.tracingStatus());
            index.put("database", db);
        }
        String status = Boolean.TRUE.equals(db.get("ok")) ? "ok" : "degraded";
        return new HealthResponse(status, props.backendUrl(), props.phoenixUiUrl(), index);
    }

    private Map<String, Object> databaseHealth() {
        Map<String, Object> out = new LinkedHashMap<>();
        String host = DatabaseConfig.databaseHost(datasourceUrl);
        try {
            JdbcTemplate jdbc = new JdbcTemplate(dataSource);
            jdbc.queryForObject("SELECT 1", Integer.class);
            out.put("ok", true);
            out.put("host", host);
        } catch (Exception ex) {
            out.put("ok", false);
            out.put("host", host);
            out.put("error", ex.getMessage());
        }
        return out;
    }
}
