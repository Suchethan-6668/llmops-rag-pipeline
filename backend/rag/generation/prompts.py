"""Step 9: Intent-aware prompt construction."""

from __future__ import annotations

from typing import Any

from backend.rag.types import QueryIntent

_BASE_TEMPLATE = (
    "You are a precise document-grounded assistant. "
    "Answer ONLY using the context below. "
    "If the context does not contain enough information, say so clearly. "
    "Do not invent facts.\n\n"
    "Context:\n"
    "---------------------\n"
    "{context_str}\n"
    "---------------------\n\n"
    "{instruction}\n\n"
    "Question: {query_str}\n\n"
    "Answer:"
)

_INTENT_INSTRUCTIONS: dict[QueryIntent, str] = {
    QueryIntent.FACTUAL: (
        "Provide a direct, factual answer citing specific details from the context."
    ),
    QueryIntent.SUMMARIZATION: (
        "Provide a concise summary of the relevant information from the context. "
        "Use bullet points if appropriate."
    ),
    QueryIntent.COMPARISON: (
        "Compare and contrast the relevant aspects found in the context. "
        "Highlight key differences and similarities."
    ),
    QueryIntent.DEFINITION: (
        "Define the term or concept using the context. "
        "Include key characteristics and examples if available."
    ),
    QueryIntent.LIST: (
        "List the relevant items found in the context. "
        "Use a numbered or bulleted list."
    ),
    QueryIntent.GENERAL: (
        "Answer the question thoroughly using only the provided context."
    ),
    QueryIntent.CHITCHAT: (
        "Respond briefly and politely. Do not invent document facts."
    ),
    QueryIntent.OUT_OF_SCOPE: (
        "Explain that you only answer questions grounded in the user's uploaded "
        "documents, and invite them to ask about those documents."
    ),
}

_NON_RAG_REPLIES: dict[QueryIntent, str] = {
    QueryIntent.CHITCHAT: (
        "Hello! I can help you ask questions about your uploaded documents. "
        "Upload a file or pick a chat topic whenever you're ready."
    ),
    QueryIntent.OUT_OF_SCOPE: (
        "That question is outside what I can answer from your indexed documents. "
        "Ask something about an uploaded PDF, Markdown, or text file and I'll "
        "ground the answer in that material."
    ),
}


def non_rag_reply(intent: QueryIntent) -> str:
    """Deterministic reply for intents that skip retrieval."""
    return _NON_RAG_REPLIES.get(
        intent,
        _NON_RAG_REPLIES[QueryIntent.OUT_OF_SCOPE],
    )


def get_intent_instruction(intent: QueryIntent) -> str:
    return _INTENT_INSTRUCTIONS.get(intent, _INTENT_INSTRUCTIONS[QueryIntent.GENERAL])


def build_prompt_template(intent: QueryIntent) -> Any:
    """Return a LlamaIndex PromptTemplate for the given query intent."""
    from llama_index.core import PromptTemplate

    instruction = get_intent_instruction(intent)
    template_str = _BASE_TEMPLATE.replace("{instruction}", instruction)
    return PromptTemplate(template_str)


def format_context_block(nodes: list[Any]) -> str:
    """Format compressed nodes into a numbered context block with source metadata."""
    blocks: list[str] = []
    for idx, node_with_score in enumerate(nodes, start=1):
        try:
            text = node_with_score.node.get_content()
            meta = getattr(node_with_score.node, "metadata", {}) or {}
        except Exception:  # noqa: BLE001
            continue

        source_parts: list[str] = []
        file_name = meta.get("file_name")
        if file_name:
            source_parts.append(str(file_name))
        page = meta.get("page_label")
        if page:
            source_parts.append(f"p.{page}")
        section = meta.get("section_title")
        if section:
            source_parts.append(str(section))

        source_label = " | ".join(source_parts) if source_parts else f"chunk {idx}"
        blocks.append(f"[{idx}] ({source_label})\n{text}")

    return "\n\n".join(blocks)


def build_prompt_metadata(intent: QueryIntent) -> dict[str, str]:
    return {
        "template": f"intent_{intent.value}",
        "instruction": get_intent_instruction(intent),
    }
