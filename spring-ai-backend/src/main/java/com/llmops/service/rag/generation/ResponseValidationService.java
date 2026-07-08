package com.llmops.service.rag.generation;

import com.llmops.config.AppProperties;
import com.llmops.service.rag.types.RagTypes.ValidationResult;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class ResponseValidationService {

    private final AppProperties props;
    private final ChatClient chatClient;

    public ValidationResult validate(String question, String answer, List<String> contexts) {
        if (!props.validationEnabled()) {
            return new ValidationResult(
                    true,
                    1.0,
                    1.0,
                    "disabled",
                    List.of(),
                    "skipped",
                    props.validationMinFaithfulness(),
                    props.validationMinRelevance());
        }

        double faithfulness = faithfulnessHeuristic(answer, contexts);
        double relevance = relevanceHeuristic(question, answer);
        String method = "heuristic";
        List<String> warnings = sentenceGroundingWarnings(answer, contexts);

        if (props.validationUseLlm()) {
            Double llmScore = llmFaithfulness(question, answer, contexts);
            if (llmScore != null) {
                faithfulness = (faithfulness + llmScore) / 2.0;
                method = "heuristic+llm";
            }
        }

        boolean passed = faithfulness >= props.validationMinFaithfulness()
                && relevance >= props.validationMinRelevance();

        if (!passed) {
            if (faithfulness < props.validationMinFaithfulness()) {
                warnings.add("Faithfulness %.2f below threshold %.2f"
                        .formatted(faithfulness, props.validationMinFaithfulness()));
            }
            if (relevance < props.validationMinRelevance()) {
                warnings.add("Relevance %.2f below threshold %.2f"
                        .formatted(relevance, props.validationMinRelevance()));
            }
        }

        return new ValidationResult(
                passed,
                faithfulness,
                relevance,
                method,
                warnings,
                "none",
                props.validationMinFaithfulness(),
                props.validationMinRelevance());
    }

    public String applyPolicy(String answer, ValidationResult validation) {
        if (validation.passed() || !props.validationEnabled()) {
            return answer;
        }
        String action = props.validationFailAction() == null
                ? "disclaimer"
                : props.validationFailAction().toLowerCase(Locale.ROOT).strip();
        return switch (action) {
            case "disclaimer" -> answer
                    + "\n\n*(Note: This answer may not be fully supported by the indexed documents. Please verify against the source material.)*";
            case "reject" ->
                    "I could not produce a sufficiently grounded answer from the indexed documents. Try rephrasing your question or uploading more relevant material.";
            default -> answer;
        };
    }

    private double faithfulnessHeuristic(String answer, List<String> contexts) {
        Set<String> answerTokens = RagTextUtils.tokenize(answer);
        if (answerTokens.isEmpty()) {
            return 0.0;
        }
        Set<String> contextTokens = contexts.stream()
                .flatMap(ctx -> RagTextUtils.tokenize(ctx).stream())
                .collect(java.util.stream.Collectors.toSet());
        if (contextTokens.isEmpty()) {
            return 0.0;
        }
        long overlap = answerTokens.stream().filter(contextTokens::contains).count();
        return (double) overlap / answerTokens.size();
    }

    private double relevanceHeuristic(String question, String answer) {
        Set<String> questionTokens = RagTextUtils.tokenize(question);
        if (questionTokens.isEmpty()) {
            return 1.0;
        }
        Set<String> answerTokens = RagTextUtils.tokenize(answer);
        if (answerTokens.isEmpty()) {
            return 0.0;
        }
        long overlap = questionTokens.stream().filter(answerTokens::contains).count();
        return Math.min(1.0, (double) overlap / questionTokens.size());
    }

    private List<String> sentenceGroundingWarnings(String answer, List<String> contexts) {
        Set<String> contextTokens = contexts.stream()
                .flatMap(ctx -> RagTextUtils.tokenize(ctx).stream())
                .collect(java.util.stream.Collectors.toSet());
        List<String> warnings = new ArrayList<>();
        for (String sentence : RagTextUtils.splitSentences(answer)) {
            if (sentence.length() <= 10) {
                continue;
            }
            Set<String> sentTokens = RagTextUtils.tokenize(sentence);
            if (sentTokens.isEmpty()) {
                continue;
            }
            double overlap = (double) sentTokens.stream().filter(contextTokens::contains).count() / sentTokens.size();
            if (overlap < 0.2) {
                String preview = sentence.length() > 80 ? sentence.substring(0, 80) + "…" : sentence;
                warnings.add("Low grounding: '" + preview + "'");
                if (warnings.size() >= 3) {
                    break;
                }
            }
        }
        return warnings;
    }

    private Double llmFaithfulness(String question, String answer, List<String> contexts) {
        try {
            String contextPreview = String.join("\n---\n", contexts.stream().limit(4).toList());
            if (contextPreview.length() > 3000) {
                contextPreview = contextPreview.substring(0, 3000);
            }
            String raw = chatClient
                    .prompt()
                    .user(
                            """
                            Rate whether the ANSWER is fully supported by the CONTEXT (0.0 to 1.0).
                            Reply with ONLY a decimal number.

                            QUESTION: %s

                            CONTEXT:
                            %s

                            ANSWER: %s

                            Score:
                            """
                                    .formatted(question, contextPreview, answer))
                    .call()
                    .content();
            if (raw == null || raw.isBlank()) {
                return null;
            }
            double score = Double.parseDouble(raw.strip().split("\\s+")[0]);
            return Math.max(0.0, Math.min(1.0, score));
        } catch (Exception ex) {
            log.warn("LLM faithfulness check failed: {}", ex.getMessage());
            return null;
        }
    }
}
