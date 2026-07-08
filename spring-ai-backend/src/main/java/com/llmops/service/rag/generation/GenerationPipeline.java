package com.llmops.service.rag.generation;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.RagTypes.GenerationPrepareResult;
import com.llmops.service.rag.types.RagTypes.ValidationResult;
import com.llmops.service.rag.types.ScoredChunk;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import com.llmops.instrumentation.RagTracingService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class GenerationPipeline {

    private final AppProperties props;
    private final ContextCompressionService compressionService;
    private final PromptBuilder promptBuilder;
    private final ResponseValidationService validationService;
    private final RagTracingService tracingService;

    @SuppressWarnings("unchecked")
    public GenerationPrepareResult prepare(String question, List<ScoredChunk> sourceNodes, QueryIntent intent) {
        if (!props.generationPipelineEnabled()) {
            return new GenerationPrepareResult(
                    sourceNodes,
                    promptBuilder.instruction(QueryIntent.GENERAL),
                    Map.of("template", "default"),
                    Map.of("enabled", false, "method", "pipeline_disabled"));
        }

        Map<String, Object> compression = compressionService.compress(sourceNodes, question);
        List<ScoredChunk> compressed = (List<ScoredChunk>) compression.get("chunks");
        Map<String, Object> compressionTrace = (Map<String, Object>) compression.get("trace");

        log.info(
                "Generation prepare: intent={}, chunks {}→{}, template={}",
                intent.name().toLowerCase(),
                sourceNodes.size(),
                compressed.size(),
                "intent_" + intent.name().toLowerCase());

        return new GenerationPrepareResult(
                compressed, promptBuilder.instruction(intent), promptBuilder.metadata(intent), compressionTrace);
    }

    public String buildPrompt(String question, GenerationPrepareResult prepare, QueryIntent intent) {
        return promptBuilder.buildPrompt(question, prepare.compressedChunks(), intent);
    }

    public FinalizeResult finalize(String question, String answer, List<String> contexts) {
        ValidationResult validation = validationService.validate(question, answer, contexts);
        String finalAnswer = validationService.applyPolicy(answer, validation);
        String action = validation.actionTaken();
        if (!validation.passed() && !finalAnswer.equals(answer)) {
            action = "reject".equalsIgnoreCase(props.validationFailAction()) ? "answer_rejected" : "disclaimer_appended";
        }
        ValidationResult withAction = new ValidationResult(
                validation.passed(),
                validation.faithfulnessScore(),
                validation.relevanceScore(),
                validation.method(),
                validation.warnings(),
                action,
                validation.minFaithfulness(),
                validation.minRelevance());
        tracingService.recordValidationSpan(withAction);
        log.info(
                "Validation: passed={} faithfulness={} relevance={} action={}",
                withAction.passed(),
                withAction.faithfulnessScore(),
                withAction.relevanceScore(),
                action);
        return new FinalizeResult(finalAnswer, withAction);
    }

    public record FinalizeResult(String answer, ValidationResult validation) {}

    public Map<String, Object> generationTrace(GenerationPrepareResult prepare, ValidationResult validation) {
        Map<String, Object> trace = new LinkedHashMap<>();
        trace.put("compression", prepare.compressionTrace());
        trace.put("prompt", prepare.promptMetadata());
        trace.put("validation", validation.toTrace());
        return trace;
    }
}
