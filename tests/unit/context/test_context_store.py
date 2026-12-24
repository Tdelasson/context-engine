"""Context items and their local storage."""

import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from context_engine.context import (
    ContextItem,
    ContextItemError,
    ContextKind,
    ContextStoreError,
    SQLiteContextStore,
)

NOON = datetime(2026, 12, 24, 12, tzinfo=UTC)
FACT = ContextItem(
    "preference:coding", ContextKind.FACT, "Prefers instrumental music", "user", NOON
)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "private" / "context.sqlite3"


@pytest.mark.parametrize(
    "change",
    [
        {"item_id": " "},
        {"text": ""},
        {"source": ""},
        {"kind": "fact"},
        {"observed_at": datetime(2026, 12, 24, 12)},
        {"expires_at": datetime(2026, 12, 25)},
        {"expires_at": NOON},
    ],
)
def test_invalid_items_are_rejected(change: dict[str, object]) -> None:
    with pytest.raises(ContextItemError):
        replace(FACT, **change)  # type: ignore[arg-type]


def test_items_survive_a_restart_with_their_times_in_utc(path: Path) -> None:
    copenhagen = timezone(timedelta(hours=1))
    event = ContextItem(
        "play:1",
        ContextKind.EVENT,
        'Played "Blå time"\nwhile coding',
        "history",
        datetime(2026, 12, 24, 13, tzinfo=copenhagen),
        NOON + timedelta(days=1),
    )
    store = SQLiteContextStore(path)
    store.save(event)
    store.save(FACT)
    assert SQLiteContextStore(path).list_items() == (event, FACT)
    assert event.observed_at.isoformat() == "2026-12-24T12:00:00+00:00"


def test_saving_the_same_id_replaces_the_fact(path: Path) -> None:
    store = SQLiteContextStore(path)
    store.save(FACT)
    store.save(replace(FACT, text="Prefers silence"))
    assert [item.text for item in store.list_items()] == ["Prefers silence"]


def test_deleted_text_is_gone_from_the_file(path: Path) -> None:
    store = SQLiteContextStore(path)
    store.save(FACT)
    assert b"instrumental" in path.read_bytes()
    assert store.delete(FACT.item_id) and not store.delete(FACT.item_id)
    assert b"instrumental" not in path.read_bytes()
    store.save(FACT)
    assert (store.clear(), store.list_items()) == (1, ())
    assert b"instrumental" not in path.read_bytes()


def test_the_file_is_private(path: Path) -> None:
    SQLiteContextStore(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_threads_can_share_a_store(path: Path) -> None:
    store = SQLiteContextStore(path)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: store.save(replace(FACT, item_id=f"fact:{n}")), range(20)))
    assert len(store.list_items()) == 20


def test_unusable_files_are_reported_and_left_alone(path: Path) -> None:
    path.parent.mkdir()
    path.write_bytes(b"not a database, but maybe important" * 50)
    before = path.read_bytes()
    with pytest.raises(ContextStoreError):
        SQLiteContextStore(path)
    assert path.read_bytes() == before


def test_newer_files_and_invalid_rows_are_rejected(path: Path) -> None:
    store = SQLiteContextStore(path)
    store.save(FACT)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("UPDATE context_items SET kind = 'rumour'")
    with pytest.raises(ContextStoreError, match="invalid item"):
        store.list_items()
    with connection:
        connection.execute("PRAGMA user_version = 2")
    connection.close()
    with pytest.raises(ContextStoreError, match="schema 2"):
        SQLiteContextStore(path)
