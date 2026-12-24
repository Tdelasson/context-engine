"""Local persistence for context items."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Protocol

from context_engine.context.items import ContextItem, ContextItemError, ContextKind

SCHEMA_VERSION = 1


class ContextStoreError(RuntimeError):
    """Raised when stored context cannot be read or changed."""


class ContextStore(Protocol):
    """Everything stored can be listed and deleted by the user."""

    def save(self, item: ContextItem) -> None: ...

    def list_items(self) -> tuple[ContextItem, ...]: ...

    def delete(self, item_id: str) -> bool: ...

    def clear(self) -> int: ...


class SQLiteContextStore:
    """Context in one private local file.

    Each operation opens its own connection, so runs on other threads can share a store.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Personal data: a new file is readable by its owner only.
            path.touch(mode=0o600, exist_ok=True)
        except OSError as exc:
            raise ContextStoreError(f"Cannot create the context file: {exc}") from exc
        with self._connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise ContextStoreError(
                    f"The context file uses schema {version}; this version supports "
                    f"{SCHEMA_VERSION}."
                )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS context_items ("
                "item_id TEXT PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, "
                "source TEXT NOT NULL, observed_at TEXT NOT NULL, expires_at TEXT)"
            )
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def save(self, item: ContextItem) -> None:
        """Add an item, or replace the one with the same ID."""
        with self._connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO context_items VALUES (?, ?, ?, ?, ?, ?)",
                (
                    item.item_id,
                    item.kind.value,
                    item.text,
                    item.source,
                    item.observed_at.isoformat(),
                    None if item.expires_at is None else item.expires_at.isoformat(),
                ),
            )

    def list_items(self) -> tuple[ContextItem, ...]:
        """Return every item, expired ones included, ordered by ID."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT item_id, kind, text, source, observed_at, expires_at "
                "FROM context_items ORDER BY item_id"
            ).fetchall()
        try:
            return tuple(
                ContextItem(
                    item_id=item_id,
                    kind=ContextKind(kind),
                    text=text,
                    source=source,
                    observed_at=datetime.fromisoformat(observed_at),
                    expires_at=None if expires_at is None else datetime.fromisoformat(expires_at),
                )
                for item_id, kind, text, source, observed_at, expires_at in rows
            )
        except (ContextItemError, TypeError, ValueError) as exc:
            raise ContextStoreError(f"The context file holds an invalid item: {exc}") from exc

    def delete(self, item_id: str) -> bool:
        """Delete one item and return whether it existed."""
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM context_items WHERE item_id = ?", (item_id,))
            return cursor.rowcount == 1

    def clear(self) -> int:
        """Delete every item and return how many there were."""
        with self._connect() as connection:
            return connection.execute("DELETE FROM context_items WHERE true").rowcount

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self._path)
            try:
                # Overwrite deleted text in the file instead of only unlinking it.
                connection.execute("PRAGMA secure_delete = ON")
                with connection:
                    yield connection
            finally:
                connection.close()
        except sqlite3.Error as exc:
            raise ContextStoreError(f"The context file could not be used: {exc}") from exc
