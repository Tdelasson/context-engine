"""Context about the user's situation: items, local storage and selection (ADR-020)."""

from context_engine.context.items import ContextItem, ContextItemError, ContextKind
from context_engine.context.selection import (
    ContextDecision,
    ContextSelection,
    ContextSelectionConfig,
    ContextSelectionError,
    SelectionReason,
    estimate_tokens,
    render_context,
    select_context,
)
from context_engine.context.store import ContextStore, ContextStoreError, SQLiteContextStore

__all__ = [
    "ContextDecision",
    "ContextItem",
    "ContextItemError",
    "ContextKind",
    "ContextSelection",
    "ContextSelectionConfig",
    "ContextSelectionError",
    "ContextStore",
    "ContextStoreError",
    "SQLiteContextStore",
    "SelectionReason",
    "estimate_tokens",
    "render_context",
    "select_context",
]
