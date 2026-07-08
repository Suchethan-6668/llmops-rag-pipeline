package com.llmops.service.rag.query;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.RagTypes.QueryPipelineResult;
import com.llmops.service.rag.types.RagTypes.QueryTransformation;
import com.llmops.service.rag.types.RagTypes.QueryUnderstanding;
import com.llmops.service.rag.types.RagTypes.RouteDecision;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class QueryPipeline {

    private final AppProperties props;
    private final QueryUnderstandingService understandingService;
    private final QueryTransformationService transformationService;
    private final DocumentCatalogBuilder catalogBuilder;
    private final QueryRoutingService routingService;

    public QueryPipelineResult run(String question, List<Document> catalog, List<String> userSelectedFilenames) {
        if (!props.queryPipelineEnabled()) {
            QueryUnderstanding understanding = new QueryUnderstanding(question.strip(), QueryIntent.GENERAL);
            QueryTransformation transformation = new QueryTransformation(List.of(question.strip()));
            RouteDecision routing = new RouteDecision(
                    userSelectedFilenames == null ? List.of() : userSelectedFilenames,
                    userSelectedFilenames == null || userSelectedFilenames.isEmpty(),
                    0.0,
                    "pipeline_disabled");
            return new QueryPipelineResult(understanding, transformation, routing);
        }

        QueryUnderstanding understanding = understandingService.understand(question);
        QueryTransformation transformation = transformationService.transform(understanding);
        var catalogEntries = catalogBuilder.buildFromCatalog(catalog);
        RouteDecision routing = routingService.route(understanding, catalogEntries, userSelectedFilenames);

        log.info(
                "Query pipeline: intent={} queries={} routed={}",
                understanding.intent().name().toLowerCase(),
                transformation.retrievalQueries().size(),
                routing.searchAll() ? "all" : routing.targetFilenames());

        return new QueryPipelineResult(understanding, transformation, routing);
    }
}
