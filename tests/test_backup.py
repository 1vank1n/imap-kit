"""Тесты операции backup (экспорт .eml + сайдкар, инкрементальность)."""

from __future__ import annotations

from pathlib import Path

from imap_kit.operations import backup
from tests.fakes import FakeBackend, FakeFolder, message


def test_backup_exports_eml_and_index(tmp_path: Path) -> None:
    backend = FakeBackend(
        [FakeFolder(name="INBOX", messages=[message("1"), message("2")], next_uid=3)]
    )
    result = backup(backend, tmp_path, folder="INBOX")
    assert result.total_exported == 2
    folder_dir = tmp_path / "INBOX"
    assert (folder_dir / "1.eml").exists()
    assert (folder_dir / "2.eml").exists()
    lines = (folder_dir / "index.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2


def test_backup_is_incremental(tmp_path: Path) -> None:
    backend = FakeBackend([FakeFolder(name="INBOX", messages=[message("1")], next_uid=2)])
    backup(backend, tmp_path, folder="INBOX")
    again = backup(backend, tmp_path, folder="INBOX")
    assert again.total_exported == 0
    assert again.total_skipped == 1


def test_backup_all_skips_service_folders(tmp_path: Path) -> None:
    backend = FakeBackend(
        [
            FakeFolder(name="INBOX", messages=[message("1")], next_uid=2),
            FakeFolder(name="Spam", messages=[message("9")], next_uid=10),
        ]
    )
    result = backup(backend, tmp_path)
    folders = {f.folder for f in result.folders}
    assert "Spam" not in folders
    assert (tmp_path / "INBOX").exists()
    assert not (tmp_path / "Spam").exists()
