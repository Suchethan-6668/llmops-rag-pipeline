package com.llmops.service.rag;

import java.util.List;
import java.util.Map;

public record RagQueryResult(
        String answer,
        List<String> contexts,
        int sourceCount,
        Map<String, Object> queryTrace,
        Map<String, Object> validation) {}
