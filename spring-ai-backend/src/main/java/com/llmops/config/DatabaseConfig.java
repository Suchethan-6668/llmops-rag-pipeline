package com.llmops.config;

import java.net.URI;
import java.util.Set;
import org.springframework.boot.autoconfigure.jdbc.DataSourceProperties;
import org.springframework.boot.jdbc.DataSourceBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import javax.sql.DataSource;

@Configuration
public class DatabaseConfig {

    private static final Set<String> SSL_HOST_MARKERS =
            Set.of("neon.tech", "supabase.com", "supabase.co");

    @Bean
    @Primary
    DataSource dataSource(DataSourceProperties properties, AppProperties appProperties) {
        String url = properties.determineUrl();
        url = applySslParams(url, appProperties.databaseSslVerify());

        return DataSourceBuilder.create()
                .url(url)
                .username(properties.determineUsername())
                .password(properties.determinePassword())
                .build();
    }

    static String applySslParams(String jdbcUrl, boolean verifySsl) {
        if (jdbcUrl == null || jdbcUrl.isBlank()) {
            return jdbcUrl;
        }
        String host = "";
        try {
            String withoutPrefix = jdbcUrl.replaceFirst("^jdbc:", "");
            host = URI.create(withoutPrefix).getHost();
        } catch (Exception ignored) {
            return jdbcUrl;
        }
        if (host == null) {
            return jdbcUrl;
        }
        String lowerHost = host.toLowerCase();
        boolean needsSsl = SSL_HOST_MARKERS.stream().anyMatch(lowerHost::contains)
                || jdbcUrl.toLowerCase().contains("sslmode=require")
                || jdbcUrl.toLowerCase().contains("ssl=true");
        if (!needsSsl) {
            return jdbcUrl;
        }
        if (jdbcUrl.contains("sslmode=")) {
            return jdbcUrl;
        }
        String sslMode = verifySsl ? "verify-full" : "require";
        String separator = jdbcUrl.contains("?") ? "&" : "?";
        return jdbcUrl + separator + "sslmode=" + sslMode;
    }

    public static String databaseHost(String jdbcUrl) {
        if (jdbcUrl == null || jdbcUrl.isBlank()) {
            return "configured";
        }
        try {
            String withoutPrefix = jdbcUrl.replaceFirst("^jdbc:", "");
            String host = URI.create(withoutPrefix).getHost();
            return host == null || host.isBlank() ? "configured" : host;
        } catch (Exception ex) {
            return "configured";
        }
    }
}
