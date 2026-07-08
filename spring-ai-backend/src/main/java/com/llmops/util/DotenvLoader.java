package com.llmops.util;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Loads the repo-root {@code .env} before Spring starts (mirrors Python {@code load_dotenv}).
 * Values are applied as system properties only when not already set in the OS environment.
 */
public final class DotenvLoader {

    private static final Logger log = LoggerFactory.getLogger(DotenvLoader.class);
    private static final String LOADED_MARKER = "llmops.dotenv.loaded";

    private DotenvLoader() {}

    public static void load() {
        if ("true".equals(System.getProperty(LOADED_MARKER))) {
            return;
        }

        Path envFile = findEnvFile();
        if (envFile == null) {
            log.warn("No .env file found — set GOOGLE_API_KEY in the IDE run configuration or environment");
            return;
        }
        Path projectRoot = envFile.getParent();
        Map<String, String> vars = parse(envFile);
        int applied = 0;
        for (var entry : vars.entrySet()) {
            String key = entry.getKey();
            if (isAlreadySet(key)) {
                continue;
            }
            String value = entry.getValue();
            if (isRelativePathKey(key) && !value.startsWith("/")) {
                value = projectRoot.resolve(value).normalize().toString();
            }
            System.setProperty(key, value);
            applied++;
        }
        syncApiKeyAliases();
        System.setProperty(LOADED_MARKER, "true");
        log.info("Loaded .env from {} ({} properties applied)", envFile, applied);
    }

    private static Path findEnvFile() {
        Path cwd = Path.of(System.getProperty("user.dir", ".")).toAbsolutePath().normalize();
        List<Path> candidates = List.of(
                cwd.resolve(".env"),
                cwd.resolve("spring-ai-backend").resolve("..").normalize().resolve(".env"),
                cwd.getParent() != null ? cwd.getParent().resolve(".env") : cwd.resolve(".env"));
        for (Path candidate : candidates) {
            if (Files.isRegularFile(candidate)) {
                return candidate.normalize();
            }
        }
        return null;
    }

    private static Map<String, String> parse(Path envFile) {
        Map<String, String> vars = new LinkedHashMap<>();
        try {
            for (String line : Files.readAllLines(envFile)) {
                String trimmed = line.trim();
                if (trimmed.isEmpty() || trimmed.startsWith("#")) {
                    continue;
                }
                if (trimmed.startsWith("export ")) {
                    trimmed = trimmed.substring("export ".length()).trim();
                }
                int eq = trimmed.indexOf('=');
                if (eq <= 0) {
                    continue;
                }
                String key = trimmed.substring(0, eq).trim();
                String value = stripQuotes(trimmed.substring(eq + 1).trim());
                vars.put(key, value);
            }
        } catch (IOException e) {
            log.warn("Failed to read .env: {}", e.getMessage());
        }
        return vars;
    }

    private static String stripQuotes(String value) {
        if (value.length() >= 2) {
            char first = value.charAt(0);
            char last = value.charAt(value.length() - 1);
            if ((first == '"' && last == '"') || (first == '\'' && last == '\'')) {
                return value.substring(1, value.length() - 1);
            }
        }
        return value;
    }

    private static boolean isAlreadySet(String key) {
        String env = System.getenv(key);
        if (env != null && !env.isBlank()) {
            return true;
        }
        String prop = System.getProperty(key);
        return prop != null && !prop.isBlank();
    }

    private static boolean isRelativePathKey(String key) {
        return key.endsWith("_DIR") || "DATA_DIR".equals(key);
    }

    /** Mirror Python config: keep GOOGLE_API_KEY and GEMINI_API_KEY in sync. */
    private static void syncApiKeyAliases() {
        String apiKey = firstNonBlank(
                System.getenv("GEMINI_API_KEY"),
                System.getenv("GOOGLE_API_KEY"),
                System.getProperty("GEMINI_API_KEY"),
                System.getProperty("GOOGLE_API_KEY"));
        if (apiKey == null || apiKey.isBlank()) {
            return;
        }
        if (!isAlreadySet("GOOGLE_API_KEY")) {
            System.setProperty("GOOGLE_API_KEY", apiKey);
        }
        if (!isAlreadySet("GEMINI_API_KEY")) {
            System.setProperty("GEMINI_API_KEY", apiKey);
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
