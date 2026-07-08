package com.llmops.service.rag.retrieval;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** BM25 Okapi sparse retrieval (port of Python rank-bm25). */
public final class Bm25Okapi {

    private static final double K1 = 1.5;
    private static final double B = 0.75;

    private final List<List<String>> corpus;
    private final Map<String, Double> idf;
    private final double avgDl;
    private final List<Integer> docLens;

    public Bm25Okapi(List<List<String>> corpus) {
        this.corpus = corpus;
        this.docLens = corpus.stream().map(List::size).toList();
        this.avgDl = docLens.stream().mapToInt(Integer::intValue).average().orElse(0.0);
        this.idf = computeIdf(corpus);
    }

    public double[] getScores(List<String> queryTokens) {
        double[] scores = new double[corpus.size()];
        for (int idx = 0; idx < corpus.size(); idx++) {
            scores[idx] = scoreDocument(corpus.get(idx), queryTokens, docLens.get(idx));
        }
        return scores;
    }

    private double scoreDocument(List<String> docTokens, List<String> queryTokens, int docLen) {
        Map<String, Integer> docFreq = new HashMap<>();
        for (String token : docTokens) {
            docFreq.merge(token, 1, Integer::sum);
        }
        double score = 0.0;
        for (String term : queryTokens) {
            int tf = docFreq.getOrDefault(term, 0);
            if (tf == 0) {
                continue;
            }
            double idfVal = idf.getOrDefault(term, 0.0);
            double denom = tf + K1 * (1 - B + B * docLen / Math.max(avgDl, 1.0));
            score += idfVal * (tf * (K1 + 1)) / denom;
        }
        return score;
    }

    private static Map<String, Double> computeIdf(List<List<String>> docs) {
        Map<String, Integer> df = new HashMap<>();
        for (List<String> doc : docs) {
            doc.stream().distinct().forEach(t -> df.merge(t, 1, Integer::sum));
        }
        int n = docs.size();
        Map<String, Double> result = new HashMap<>();
        for (var entry : df.entrySet()) {
            int freq = entry.getValue();
            result.put(entry.getKey(), Math.log(1 + (n - freq + 0.5) / (freq + 0.5)));
        }
        return result;
    }
}
