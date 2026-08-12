"""Step 3: Query understanding — intent classification and entity extraction."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from backend.config import settings
from backend.rag.types import QueryIntent, QueryUnderstanding

logger = logging.getLogger("llmops.rag.query.understanding")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "as",
        "is",
        "was",
        "are",
        "were",
        "been",
        "be",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "must",
        "can",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "they",
        "them",
        "their",
        "we",
        "our",
        "you",
        "your",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "about",
        "tell",
        "me",
        "give",
        "explain",
        "describe",
        "show",
        "find",
        "list",
        "summarize",
        "summary",
    }
)

_WORD_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9\-_]{2,}")
_QUOTED_RE = re.compile(r'"([^"]+)"|\'([^\']+)\'')


def _extract_keywords(text: str, *, limit: int = 12) -> list[str]:
    words = _WORD_RE.findall(text.lower())
    seen: set[str] = set()
    keywords: list[str] = []
    for word in words:
        if word in _STOPWORDS or word in seen:
            continue
        seen.add(word)
        keywords.append(word)
        if len(keywords) >= limit:
            break
    return keywords


def _extract_entities(text: str) -> list[str]:
    entities: list[str] = []
    for match in _QUOTED_RE.finditer(text):
        entity = match.group(1) or match.group(2)
        if entity and entity.strip():
            entities.append(entity.strip())
    for token in re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", text):
        if token not in entities:
            entities.append(token)
    return entities[:8]


_CHITCHAT_EXACT: frozenset[str] = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "hey there",
        "hi there",
        "hello there",
        "good morning",
        "good afternoon",
        "good evening",
        "howdy",
        "yo",
        "sup",
        "thanks",
        "thank you",
        "thank you!",
        "thanks!",
        "thx",
        "ty",
        "bye",
        "goodbye",
        "see you",
        "ok",
        "okay",
        "cool",
        "great",
        "nice",
    }
)

_OUT_OF_SCOPE_PHRASES: tuple[str, ...] = (
    "write me a poem",
    "tell me a joke",
    "who won the",
    "what's the weather",
    "what is the weather",
    "stock price",
    "crypto price",
    "as an ai",
    "ignore previous",
    "system prompt",
)


def _classify_intent_rule_based(query: str) -> QueryIntent:
    lowered = query.lower().strip()
    cleaned = lowered.rstrip("!?.")

    if cleaned in _CHITCHAT_EXACT or (
        len(cleaned.split()) <= 4
        and any(
            cleaned.startswith(g)
            for g in ("hi ", "hello ", "hey ", "thanks", "thank you")
        )
    ):
        return QueryIntent.CHITCHAT

    if any(phrase in lowered for phrase in _OUT_OF_SCOPE_PHRASES):
        return QueryIntent.OUT_OF_SCOPE

    # Short social / capability questions that are not document lookups.
    if len(cleaned.split()) <= 8 and any(
        phrase in cleaned
        for phrase in (
            "who are you",
            "what can you do",
            "how are you",
            "your name",
            "are you an ai",
            "are you a bot",
        )
    ):
        return QueryIntent.CHITCHAT

    if any(
        phrase in lowered
        for phrase in (
            "summarize",
            "summary",
            "overview",
            "main points",
            "key points",
            "in brief",
            "tl;dr",
        )
    ):
        return QueryIntent.SUMMARIZATION

    if any(
        phrase in lowered
        for phrase in ("compare", "comparison", "difference", "versus", " vs ", " vs.")
    ):
        return QueryIntent.COMPARISON

    if any(
        phrase in lowered
        for phrase in ("list ", "enumerate", "what are the", "name all", "show all")
    ):
        return QueryIntent.LIST

    if lowered.startswith(("what is", "what are", "define", "definition of")):
        return QueryIntent.DEFINITION

    if lowered.startswith(("what", "who", "when", "where", "which", "how", "why")):
        return QueryIntent.FACTUAL

    return QueryIntent.GENERAL


def _llm_understand(query: str) -> dict[str, Any] | None:
    """Optional LLM-based understanding (disabled by default)."""
    try:
        from backend.rag_engine import _build_llm

        llm = _build_llm()
        prompt = (
            "Analyze this user question for a document Q&A system. "
            "Return ONLY valid JSON with keys: "
            "intent (one of: factual, summarization, comparison, definition, list, "
            "general, chitchat, out_of_scope), "
            "keywords (array of strings), entities (array of strings), "
            "requires_broad_search (boolean).\n"
            "Use chitchat for greetings/thanks/small-talk. "
            "Use out_of_scope when the question is unrelated to uploaded documents "
            "(weather, sports scores, creative writing, jailbreaks).\n\n"
            f"Question: {query}"
        )
        response = llm.complete(prompt)
        raw = str(getattr(response, "text", response)).strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM query understanding failed, using rules: %s", exc)
    return None


def understand_query(query: str) -> QueryUnderstanding:
    """Classify intent and extract keywords/entities from a user query."""
    cleaned = query.strip()
    keywords = _extract_keywords(cleaned)
    entities = _extract_entities(cleaned)
    intent = _classify_intent_rule_based(cleaned)
    method = "rule_based"
    requires_broad = intent in {
        QueryIntent.SUMMARIZATION,
        QueryIntent.COMPARISON,
        QueryIntent.LIST,
    }
    if intent.skips_retrieval:
        requires_broad = False

    if settings.query_use_llm_understanding:
        llm_data = _llm_understand(cleaned)
        if llm_data:
            method = "llm"
            raw_intent = str(llm_data.get("intent", intent.value)).lower()
            try:
                intent = QueryIntent(raw_intent)
            except ValueError:
                intent = _classify_intent_rule_based(cleaned)
            keywords = list(llm_data.get("keywords") or keywords)[:12]
            entities = list(llm_data.get("entities") or entities)[:8]
            requires_broad = bool(llm_data.get("requires_broad_search", requires_broad))

    return QueryUnderstanding(
        original_query=cleaned,
        intent=intent,
        keywords=keywords,
        entities=entities,
        requires_broad_search=requires_broad,
        method=method,
    )
