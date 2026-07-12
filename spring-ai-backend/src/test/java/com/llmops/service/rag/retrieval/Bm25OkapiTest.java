package com.llmops.service.rag.retrieval;

import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import org.junit.jupiter.api.Test;

class Bm25OkapiTest {

    @Test
    void scoresDocumentContainingQueryTermsHigher() {
        List<List<String>> corpus = List.of(
                List.of("password", "reset", "email"),
                List.of("weather", "forecast", "rain"),
                List.of("password", "account", "security"));
        Bm25Okapi bm25 = new Bm25Okapi(corpus);
        double[] scores = bm25.getScores(List.of("password", "reset"));
        assertTrue(scores[0] > scores[1]);
        assertTrue(scores[0] > 0);
    }
}
