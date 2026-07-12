package com.llmops;

import com.llmops.config.AppProperties;

/** Shared AppProperties factory for unit tests. */
public final class TestAppProperties {
    private TestAppProperties() {}

    public static AppProperties withAuth(
            boolean authRequired, String supabaseUrl, String jwtSecret) {
        return new AppProperties(
                "http://localhost:8081",
                "http://localhost:6006",
                "http://localhost:6006",
                "test",
                false,
                true,
                "../data",
                "../data/uploads",
                "../data/chroma",
                "simple",
                "localhost",
                8100,
                512,
                50,
                4,
                10,
                20_971_520L,
                ".pdf,.txt,.md",
                authRequired,
                "local@localhost",
                "Local User",
                supabaseUrl,
                jwtSecret,
                "",
                "http://localhost:5173",
                true,
                false,
                false,
                500,
                16,
                1.0,
                6,
                2.0,
                60.0,
                true,
                false,
                false,
                3,
                true,
                0.15,
                3,
                true,
                60,
                3,
                true,
                "ms-marco-MiniLM-L-6-v2",
                512,
                true,
                true,
                8000,
                0.85,
                true,
                0.25,
                0.15,
                false,
                "disclaimer");
    }
}
