"""Contract-тесты операции migrate (идемпотентность, флаги, only/skip, dry-run)."""

from __future__ import annotations

from datetime import UTC, datetime

from imap_kit.operations import migrate
from tests.fakes import FakeBackend, FakeFolder, message


def _src_inbox() -> FakeBackend:
    inbox = FakeFolder(
        name="INBOX",
        messages=[message("1"), message("2"), message("3")],
        next_uid=4,
    )
    return FakeBackend([inbox])


def test_migrate_copies_all() -> None:
    src, dst = _src_inbox(), FakeBackend([])
    result = migrate(src, dst)
    assert result.total_copied == 3
    assert result.total_failed == 0
    assert len(dst.folder("INBOX").messages) == 3


def test_migrate_is_idempotent() -> None:
    src, dst = _src_inbox(), FakeBackend([])
    migrate(src, dst)
    again = migrate(src, dst)
    assert again.total_copied == 0
    assert again.total_skipped == 3
    assert len(dst.folder("INBOX").messages) == 3


def test_migrate_preserves_flags_and_internal_date() -> None:
    when = datetime(2020, 1, 1, tzinfo=UTC)
    inbox = FakeFolder(
        name="INBOX",
        messages=[message("1", flags=(r"\Seen", r"\Flagged"), internal_date=when)],
        next_uid=2,
    )
    src, dst = FakeBackend([inbox]), FakeBackend([])
    migrate(src, dst)
    copied = dst.folder("INBOX").messages[0]
    assert set(copied.flags) == {r"\Seen", r"\Flagged"}
    assert copied.internal_date == when


def test_migrate_skips_service_folders_by_default() -> None:
    src = FakeBackend(
        [
            FakeFolder(name="INBOX", messages=[message("1")], next_uid=2),
            FakeFolder(name="Spam", messages=[message("9")], next_uid=10),
        ]
    )
    dst = FakeBackend([])
    migrate(src, dst)
    names = {f.name for f in dst.folders()}
    assert "Spam" not in names
    assert len(dst.folder("INBOX").messages) == 1


def test_migrate_only_filter() -> None:
    src = FakeBackend(
        [
            FakeFolder(name="INBOX", messages=[message("1")], next_uid=2),
            FakeFolder(name="Archive", messages=[message("5")], next_uid=6),
        ]
    )
    dst = FakeBackend([])
    migrate(src, dst, only=["Archive"])
    names = {f.name for f in dst.folders()}
    assert names == {"Archive"}


def test_migrate_dry_run_writes_nothing() -> None:
    src, dst = _src_inbox(), FakeBackend([])
    result = migrate(src, dst, dry_run=True)
    assert result.dry_run
    assert result.total_copied == 0
    assert "INBOX" not in {f.name for f in dst.folders()}
