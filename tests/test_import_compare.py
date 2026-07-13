"""Тесты операций import (round-trip с backup) и compare."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from imap_kit.operations import backup, compare, import_messages
from tests.fakes import FakeBackend, FakeFolder, message


def test_backup_then_import_roundtrip(tmp_path: Path) -> None:
    when = datetime(2020, 1, 1, tzinfo=UTC)
    source = FakeBackend(
        [
            FakeFolder(
                name="INBOX",
                messages=[message("1", flags=(r"\Seen",), internal_date=when), message("2")],
                next_uid=3,
            )
        ]
    )
    backup(source, tmp_path, folder="INBOX")

    target = FakeBackend([])
    result = import_messages(target, tmp_path / "INBOX", folder="INBOX")
    assert result.imported == 2
    assert result.failed == 0
    restored = target.folder("INBOX").messages
    assert len(restored) == 2
    assert any(r"\Seen" in m.flags for m in restored)


def test_import_is_idempotent(tmp_path: Path) -> None:
    source = FakeBackend([FakeFolder(name="INBOX", messages=[message("1")], next_uid=2)])
    backup(source, tmp_path, folder="INBOX")
    target = FakeBackend([])
    import_messages(target, tmp_path / "INBOX", folder="INBOX")
    again = import_messages(target, tmp_path / "INBOX", folder="INBOX")
    assert again.imported == 0
    assert again.skipped == 1
    assert len(target.folder("INBOX").messages) == 1


def test_compare_detects_difference() -> None:
    a = FakeBackend([FakeFolder(name="INBOX", messages=[message("1"), message("2")], next_uid=3)])
    b = FakeBackend([FakeFolder(name="INBOX", messages=[message("1")], next_uid=2)])
    result = compare(a, b)
    assert not result.in_sync
    inbox = next(f for f in result.folders if f.folder == "INBOX")
    assert inbox.count_a == 2
    assert inbox.count_b == 1
    assert inbox.only_a == 1
    assert inbox.only_b == 0


def test_compare_in_sync() -> None:
    a = FakeBackend([FakeFolder(name="INBOX", messages=[message("1")], next_uid=2)])
    b = FakeBackend([FakeFolder(name="INBOX", messages=[message("1")], next_uid=2)])
    assert compare(a, b).in_sync
