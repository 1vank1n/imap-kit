"""Операция size: размер ящика по папкам (RFC822.SIZE)."""

from __future__ import annotations

from dataclasses import dataclass

from imap_kit.backends.base import MailboxBackend
from imap_kit.errors import FolderError
from imap_kit.models import SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress
from imap_kit.utils import human_size


@dataclass(frozen=True)
class FolderSize:
    folder: str
    messages: int
    size_bytes: int

    @property
    def size_human(self) -> str:
        return human_size(self.size_bytes)


@dataclass(frozen=True)
class SizeReport:
    folders: list[FolderSize]
    total_messages: int
    total_bytes: int

    @property
    def total_human(self) -> str:
        return human_size(self.total_bytes)


def measure_size(
    backend: MailboxBackend,
    *,
    on_progress: ProgressHook = null_progress,
) -> SizeReport:
    """Посчитать число писем и суммарный RFC822.SIZE по каждой папке ящика."""
    rows: list[FolderSize] = []
    total_messages = 0
    total_bytes = 0

    for folder in backend.folders():
        try:
            session = backend.open(folder, readonly=True)
        except FolderError:
            continue
        uids = session.search(SearchQuery())
        size = sum(meta.size for meta in session.fetch_meta(uids, want_size=True))
        session.close()

        rows.append(FolderSize(folder=folder.name, messages=len(uids), size_bytes=size))
        total_messages += len(uids)
        total_bytes += size
        on_progress(
            Progress(kind="folder-done", folder=folder.name, current=len(uids), seen_bytes=size)
        )

    return SizeReport(folders=rows, total_messages=total_messages, total_bytes=total_bytes)
