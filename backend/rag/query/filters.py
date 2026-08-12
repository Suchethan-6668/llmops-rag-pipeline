"""Build LlamaIndex metadata filters from routing decisions."""

from __future__ import annotations

from typing import Any


def build_metadata_filters(
    *,
    filenames: list[str] | None = None,
    sections: list[str] | None = None,
    user_id: str | None = None,
) -> Any | None:
    """Combine tenant, filename, and optional section filters for vector retrieval.

    ``user_id`` is always AND-ed when provided (defense-in-depth on top of
    per-user Chroma collections).
    """
    from llama_index.core.vector_stores import (
        FilterCondition,
        FilterOperator,
        MetadataFilter,
        MetadataFilters,
    )

    names = sorted({n.strip() for n in (filenames or []) if n and n.strip()})
    section_names = sorted({s.strip() for s in (sections or []) if s and s.strip()})
    tenant = (user_id or "").strip() or None

    groups: list[Any] = []

    if tenant:
        groups.append(
            MetadataFilters(
                filters=[
                    MetadataFilter(
                        key="user_id",
                        value=tenant,
                        operator=FilterOperator.EQ,
                    )
                ]
            )
        )

    if names:
        name_filters = [
            MetadataFilter(key="file_name", value=name, operator=FilterOperator.EQ)
            for name in names
        ]
        groups.append(
            MetadataFilters(
                filters=name_filters,
                condition=FilterCondition.OR if len(name_filters) > 1 else FilterCondition.AND,
            )
        )

    if section_names:
        section_filters = [
            MetadataFilter(
                key="section_title",
                value=section,
                operator=FilterOperator.EQ,
            )
            for section in section_names
        ]
        groups.append(
            MetadataFilters(
                filters=section_filters,
                condition=(
                    FilterCondition.OR if len(section_filters) > 1 else FilterCondition.AND
                ),
            )
        )

    if not groups:
        return None

    if len(groups) == 1:
        return groups[0]

    return MetadataFilters(filters=groups, condition=FilterCondition.AND)
