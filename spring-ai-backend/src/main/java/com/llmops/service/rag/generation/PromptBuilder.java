package com.llmops.service.rag.generation;

import com.llmops.service.rag.types.QueryIntent;
import com.llmops.service.rag.types.ScoredChunk;
import com.llmops.service.rag.util.RagTextUtils;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

@Component
public class PromptBuilder {

    private static final String BASE_TEMPLATE =
            """
            You are a precise document-grounded assistant.
            Answer ONLY using the context below.
            If the context does not contain enough information, say so clearly.
            Do not invent facts.

            Context:
            ---------------------
            %s
            ---------------------

            %s

            Question: %s

            Answer:""";

    private static final Map<QueryIntent, String> INTENT_INSTRUCTIONS = Map.of(
            QueryIntent.FACTUAL, "Provide a direct, factual answer citing specific details from the context.",
            QueryIntent.SUMMARIZATION,
                    "Provide a concise summary of the relevant information from the context. Use bullet points if appropriate.",
            QueryIntent.COMPARISON,
                    "Compare and contrast the relevant aspects found in the context. Highlight key differences and similarities.",
            QueryIntent.DEFINITION,
                    "Define the term or concept using the context. Include key characteristics and examples if available.",
            QueryIntent.LIST, "List the relevant items found in the context. Use a numbered or bulleted list.",
            QueryIntent.GENERAL, "Answer the question thoroughly using only the provided context.");

    public String instruction(QueryIntent intent) {
        return INTENT_INSTRUCTIONS.getOrDefault(intent, INTENT_INSTRUCTIONS.get(QueryIntent.GENERAL));
    }

    public String formatContextBlock(List<ScoredChunk> nodes) {
        List<String> blocks = new ArrayList<>();
        for (int idx = 0; idx < nodes.size(); idx++) {
            ScoredChunk node = nodes.get(idx);
            Map<String, Object> meta = node.document().getMetadata();
            List<String> sourceParts = new ArrayList<>();
            String fileName = RagTextUtils.metadataString(node.document(), "file_name");
            if (!fileName.isBlank()) {
                sourceParts.add(fileName);
            }
            String page = RagTextUtils.metadataString(node.document(), "page_label");
            if (!page.isBlank()) {
                sourceParts.add("p." + page);
            }
            String section = RagTextUtils.metadataString(node.document(), "section_title");
            if (!section.isBlank()) {
                sourceParts.add(section);
            }
            String sourceLabel = sourceParts.isEmpty() ? "chunk " + (idx + 1) : String.join(" | ", sourceParts);
            blocks.add("[%d] (%s)\n%s".formatted(idx + 1, sourceLabel, node.text()));
        }
        return String.join("\n\n", blocks);
    }

    public String buildPrompt(String question, List<ScoredChunk> nodes, QueryIntent intent) {
        return BASE_TEMPLATE.formatted(formatContextBlock(nodes), instruction(intent), question);
    }

    public Map<String, String> metadata(QueryIntent intent) {
        return Map.of("template", "intent_" + intent.name().toLowerCase(), "instruction", instruction(intent));
    }
}
