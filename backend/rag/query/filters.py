"""Build LlamaIndex metadata filters from routing decisions."""

from __future__ import annotations

from typing import Any


def build_metadata_filters(
    *,
    filenames: list[str] | None = None,
    sections: list[str] | None = None,
) -> Any | None:
    """Combine filename and optional section filters for vector retrieval."""
    from llama_index.core.vector_stores import (
        FilterCondition,
        FilterOperator,
        MetadataFilter,
        MetadataFilters,
    )

    names = sorted({n.strip() for n in (filenames or []) if n and n.strip()})
    section_names = sorted({s.strip() for s in (sections or []) if s and s.strip()})

    filters: list[MetadataFilter] = []

    if len(names) == 1:
        filters.append(
            MetadataFilter(key="file_name", value=names[0], operator=FilterOperator.EQ)
        )
    elif len(names) > 1:
        filters.extend(
            MetadataFilter(key="file_name", value=name, operator=FilterOperator.EQ)
            for name in names
        )

    if len(section_names) == 1:
        filters.append(
            MetadataFilter(
                key="section_title",
                value=section_names[0],
                operator=FilterOperator.EQ,
            )
        )
    elif len(section_names) > 1:
        filters.extend(
            MetadataFilter(
                key="section_title", value=section, operator=FilterOperator.EQ
            )
            for section in section_names
        )

    if not filters:
        return None

    if len(filters) == 1:
        return MetadataFilters(filters=filters)

    # Filename OR-group combined with section OR-group via AND when both present.
    if names and section_names:
        name_filters = [
            MetadataFilter(key="file_name", value=name, operator=FilterOperator.EQ)
            for name in names
        ]
        section_filters = [
            MetadataFilter(
                key="section_title", value=section, operator=FilterOperator.EQ
            )
            for section in section_names
        ]
        return MetadataFilters(
            filters=[
                MetadataFilters(filters=name_filters, condition=FilterCondition.OR),
                MetadataFilters(filters=section_filters, condition=FilterCondition.OR),
            ],
            condition=FilterCondition.AND,
        )

    return MetadataFilters(filters=filters, condition=FilterCondition.OR)
