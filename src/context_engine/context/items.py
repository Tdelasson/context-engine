"""Typed context about the user's situation, separate from retrievable knowledge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class ContextItemError(ValueError):
    """Raised when a context item is invalid."""


class ContextKind(StrEnum):
    """A fact holds until it is replaced; an event happened at one moment."""

    FACT = "fact"
    EVENT = "event"


@dataclass(frozen=True, slots=True)
class ContextItem:
    """One statement about the user. Saving another item with the same ID replaces it."""

    item_id: str
    kind: ContextKind
    text: str
    source: str
    observed_at: datetime
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("item_id", "text", "source"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ContextItemError(f"Context {name} must be a nonblank string.")
        if not isinstance(self.kind, ContextKind):
            raise ContextItemError("Context kind must be a ContextKind.")
        object.__setattr__(self, "observed_at", _as_utc(self.observed_at, "observed_at"))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", _as_utc(self.expires_at, "expires_at"))
            if self.expires_at <= self.observed_at:
                raise ContextItemError("Context must expire after it was observed.")

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at <= now


def _as_utc(value: object, name: str) -> datetime:
    """Times without a time zone are ambiguous, so they are rejected instead of guessed."""
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ContextItemError(f"Context {name} must be a datetime with a time zone.")
    return value.astimezone(UTC)
