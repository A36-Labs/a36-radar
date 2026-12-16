"""Synthetic reviewed content for tests downstream of article clearance."""
from copy import deepcopy


def reviewed_copy(story, sources, now):
    # Callers still exercise the production source gate. Each test chooses
    # whether its synthetic review covers links by supplying them in the row.
    return {field: deepcopy(story[field]) for field in (
        "headline", "summary", "company", "amount", "currency", "stage", "investors", "related"
    )}
