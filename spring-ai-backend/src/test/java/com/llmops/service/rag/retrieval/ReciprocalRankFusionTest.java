package com.llmops.service.rag.retrieval;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.llmops.service.rag.types.ScoredChunk;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.ai.document.Document;

class ReciprocalRankFusionTest {

    @Test
    void fusesRanksPreferringDocumentsHighInBothLists() {
        ScoredChunk a = chunk("a", "alpha");
        ScoredChunk b = chunk("b", "bravo");
        ScoredChunk c = chunk("c", "charlie");

        // a ranks #1 in vector only; b ranks #1 in both → b wins RRF
        List<ScoredChunk> vector = List.of(a, b, c);
        List<ScoredChunk> bm25 = List.of(b, c, a);

        List<ScoredChunk> fused = ReciprocalRankFusion.fuse(List.of(vector, bm25), 60);

        assertEquals(3, fused.size());
        assertEquals("b", fused.get(0).id());
        assertTrue(fused.get(0).score() > fused.get(1).score());
        assertTrue(fused.get(1).score() > fused.get(2).score());
    }

    @Test
    void mergeQueryResultsLimitsTopK() {
        ScoredChunk a = chunk("a", "alpha");
        ScoredChunk b = chunk("b", "bravo");
        ScoredChunk c = chunk("c", "charlie");
        List<ScoredChunk> merged =
                ReciprocalRankFusion.mergeQueryResults(List.of(List.of(a, b, c), List.of(c, b)), 2, 60);
        assertEquals(2, merged.size());
    }

    private static ScoredChunk chunk(String id, String text) {
        Document doc = new Document(id, text, Map.of("file_name", "f.txt"));
        return new ScoredChunk(doc, 1.0);
    }
}
