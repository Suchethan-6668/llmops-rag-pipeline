package com.llmops.service.rag.query;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.RagTypes.DocumentCatalogEntry;
import com.llmops.service.rag.types.RagTypes.QueryUnderstanding;
import com.llmops.service.rag.types.RagTypes.RouteDecision;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class QueryRoutingService {

    private final AppProperties props;

    public RouteDecision route(
            QueryUnderstanding understanding, List<DocumentCatalogEntry> catalog, List<String> userSelectedFilenames) {
        if (userSelectedFilenames != null && !userSelectedFilenames.isEmpty()) {
            List<String> names = userSelectedFilenames.stream()
                    .map(String::strip)
                    .filter(s -> !s.isBlank())
                    .distinct()
                    .sorted()
                    .toList();
            return new RouteDecision(names, List.of(), false, 1.0, "user_selected_documents");
        }

        if (!props.queryRoutingEnabled() || catalog.isEmpty()) {
            return new RouteDecision(List.of(), true, 0.0, "routing_disabled_or_empty_catalog");
        }

        if (understanding.requiresBroadSearch()) {
            return new RouteDecision(
                    List.of(), true, 0.0, "broad_search_intent:" + understanding.intent().name().toLowerCase(Locale.ROOT));
        }

        Set<String> queryTokens = RagTextUtils.tokenize(understanding.originalQuery());
        queryTokens.addAll(understanding.keywords());
        understanding.entities().forEach(e -> queryTokens.addAll(RagTextUtils.tokenize(e)));

        List<Map.Entry<DocumentCatalogEntry, Double>> scored = catalog.stream()
                .map(entry -> Map.entry(entry, scoreDocument(entry, queryTokens, understanding.entities())))
                .sorted(Comparator.comparingDouble((Map.Entry<DocumentCatalogEntry, Double> e) -> e.getValue())
                        .reversed())
                .toList();

        double minScore = props.queryRoutingMinScore();
        List<Map.Entry<DocumentCatalogEntry, Double>> candidates =
                scored.stream().filter(e -> e.getValue() >= minScore).toList();

        if (candidates.isEmpty()) {
            return new RouteDecision(List.of(), true, 0.0, "no_document_met_routing_threshold");
        }

        double topScore = candidates.getFirst().getValue();
        List<String> selected = candidates.stream()
                .limit(props.queryRoutingMaxDocuments())
                .map(e -> e.getKey().fileName())
                .toList();
        List<String> sections = matchSections(catalog, selected, queryTokens);

        log.info("Routed query to {} document(s) (confidence={}): {}", selected.size(), topScore, selected);
        return new RouteDecision(selected, sections, false, topScore, "metadata_keyword_match");
    }

    private double scoreDocument(DocumentCatalogEntry entry, Set<String> queryTokens, List<String> entities) {
        if (queryTokens.isEmpty()) {
            return 0.0;
        }
        Set<String> titleTokens = RagTextUtils.tokenize(entry.documentTitle());
        Set<String> keywordTokens = RagTextUtils.tokenize(String.join(" ", entry.keywords()));
        Set<String> filenameTokens =
                RagTextUtils.tokenize(entry.fileName().replace("_", " ").replace("-", " "));
        Set<String> sectionTokens = entry.sectionTitles().stream()
                .flatMap(s -> RagTextUtils.tokenize(s).stream())
                .collect(Collectors.toSet());

        double titleOverlap = overlap(queryTokens, titleTokens);
        double keywordOverlap = overlap(queryTokens, keywordTokens);
        double filenameOverlap = overlap(queryTokens, filenameTokens);
        double sectionOverlap = overlap(queryTokens, sectionTokens);

        double score = 0.35 * titleOverlap + 0.30 * keywordOverlap + 0.20 * filenameOverlap + 0.15 * sectionOverlap;

        for (String entity : entities) {
            String lower = entity.toLowerCase(Locale.ROOT);
            if (entry.documentTitle().toLowerCase(Locale.ROOT).contains(lower)) {
                score += 0.25;
            }
            if (entry.fileName().toLowerCase(Locale.ROOT).contains(lower)) {
                score += 0.15;
            }
            if (entry.keywords().stream().anyMatch(kw -> kw.toLowerCase(Locale.ROOT).contains(lower))) {
                score += 0.10;
            }
        }
        return Math.min(score, 1.0);
    }

    private double overlap(Set<String> a, Set<String> b) {
        if (a.isEmpty()) {
            return 0.0;
        }
        long hits = a.stream().filter(b::contains).count();
        return (double) hits / a.size();
    }

    private List<String> matchSections(
            List<DocumentCatalogEntry> catalog, List<String> targetFilenames, Set<String> queryTokens) {
        Set<String> filenameSet = Set.copyOf(targetFilenames);
        List<String> sections = new ArrayList<>();
        for (DocumentCatalogEntry entry : catalog) {
            if (!filenameSet.contains(entry.fileName())) {
                continue;
            }
            for (String section : entry.sectionTitles()) {
                if (RagTextUtils.tokenize(section).stream().anyMatch(queryTokens::contains)) {
                    sections.add(section);
                }
            }
        }
        return sections.stream().distinct().limit(5).toList();
    }
}
