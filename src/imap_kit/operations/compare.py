"""Операция compare: сверка двух ящиков по папкам (Message-ID).

Показывает по каждой папке число писем на каждой стороне и сколько уникально
только на A / только на B. Полезно проверить, что migrate перенёс всё.
"""

from __future__ import annotations

from dataclasses import dataclass

from imap_kit.backends.base import MailboxBackend
from imap_kit.models import SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress


@dataclass(frozen=True)
class FolderCompare:
    folder: str
    count_a: int
    count_b: int
    only_a: int
    only_b: int


@dataclass(frozen=True)
class CompareResult:
    folders: list[FolderCompare]

    @property
    def in_sync(self) -> bool:
        return all(f.only_a == 0 and f.only_b == 0 for f in self.folders)


def _folder_ids(backend: MailboxBackend, name: str, present: bool) -> tuple[int, set[str]]:
    if not present:
        return 0, set()
    session = backend.open(name, readonly=True)
    uids = session.search(SearchQuery())
    ids = {
        meta.message_id
        for meta in session.fetch_meta(uids, headers=("Message-ID",))
        if meta.message_id
    }
    session.close()
    return len(uids), ids


def compare(
    a: MailboxBackend,
    b: MailboxBackend,
    *,
    folders: list[str] | None = None,
    on_progress: ProgressHook = null_progress,
) -> CompareResult:
    """Сверить ящики a и b по папкам. folders — ограничить набор папок."""
    names_a = {f.name for f in a.folders()}
    names_b = {f.name for f in b.folders()}
    names = list(folders) if folders is not None else sorted(names_a | names_b)

    rows: list[FolderCompare] = []
    for name in names:
        count_a, ids_a = _folder_ids(a, name, name in names_a)
        count_b, ids_b = _folder_ids(b, name, name in names_b)
        rows.append(
            FolderCompare(
                folder=name,
                count_a=count_a,
                count_b=count_b,
                only_a=len(ids_a - ids_b),
                only_b=len(ids_b - ids_a),
            )
        )
        on_progress(Progress(kind="info", folder=name, message="compared", current=count_a))
    return CompareResult(folders=rows)
