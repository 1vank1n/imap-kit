"""Операция migrate: перенос папок между двумя ящиками.

Идемпотентно: письма, уже присутствующие в целевой папке (по Message-ID),
пропускаются. Сохраняются флаги (кроме \\Recent) и дата доставки (INTERNALDATE).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from imap_kit.backends.base import MailboxBackend
from imap_kit.errors import FolderError
from imap_kit.models import FolderInfo, SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress
from imap_kit.utils import since_after

DEFAULT_SKIP: tuple[str, ...] = ("Junk", "Spam", "Trash", "Корзина", "Спам")
_PROGRESS_EVERY = 50


@dataclass(frozen=True)
class FolderMigration:
    source: str
    target: str
    total: int
    copied: int = 0
    skipped: int = 0
    failed: int = 0


@dataclass(frozen=True)
class MigrateResult:
    folders: list[FolderMigration]
    dry_run: bool = False

    @property
    def total_copied(self) -> int:
        return sum(f.copied for f in self.folders)

    @property
    def total_skipped(self) -> int:
        return sum(f.skipped for f in self.folders)

    @property
    def total_failed(self) -> int:
        return sum(f.failed for f in self.folders)


def _target_name(folder: FolderInfo, dst_delimiter: str, folder_map: Mapping[str, str]) -> str:
    human = folder.name
    if human in folder_map:
        return folder_map[human]
    if folder.delimiter and dst_delimiter and folder.delimiter != dst_delimiter:
        return dst_delimiter.join(human.split(folder.delimiter))
    return human


def _existing_message_ids(dst: MailboxBackend, target: str) -> set[str]:
    session = dst.open(target, readonly=True)
    uids = session.search(SearchQuery())
    ids = {
        meta.message_id
        for meta in session.fetch_meta(uids, headers=("Message-ID",))
        if meta.message_id
    }
    session.close()
    return ids


def migrate(
    src: MailboxBackend,
    dst: MailboxBackend,
    *,
    only: list[str] | None = None,
    skip: tuple[str, ...] = DEFAULT_SKIP,
    folder_map: Mapping[str, str] | None = None,
    after: date | None = None,
    dry_run: bool = False,
    on_progress: ProgressHook = null_progress,
) -> MigrateResult:
    """Перенести папки src -> dst.

    only — если задан, переносятся только эти папки (без учёта регистра);
    skip — служебные папки, пропускаемые когда only не задан;
    after — переносить письма строго новее этой даты (IMAP SEARCH SINCE X+1);
    dry_run — только посчитать, ничего не копировать.
    """
    folder_map = folder_map or {}
    only_set = {name.lower() for name in only} if only else set()
    skip_set = {name.lower() for name in skip}
    query = SearchQuery(since=since_after(after) if after else None)

    src_folders = src.folders()
    dst.folders()  # заполняет разделитель приёмника
    dst_delimiter = getattr(dst, "delimiter", "/")

    results: list[FolderMigration] = []
    for folder in src_folders:
        name_l = folder.name.lower()
        if only_set:
            if name_l not in only_set:
                continue
        elif name_l in skip_set:
            continue

        target = _target_name(folder, dst_delimiter, folder_map)
        results.append(_migrate_folder(src, dst, folder, target, query, dry_run, on_progress))

    return MigrateResult(folders=results, dry_run=dry_run)


def _migrate_folder(
    src: MailboxBackend,
    dst: MailboxBackend,
    folder: FolderInfo,
    target: str,
    query: SearchQuery,
    dry_run: bool,
    on_progress: ProgressHook,
) -> FolderMigration:
    try:
        src_session = src.open(folder, readonly=True)
    except FolderError:
        return FolderMigration(source=folder.name, target=target, total=0, failed=0)

    uids = src_session.search(query)
    on_progress(Progress(kind="folder-start", folder=folder.name, total=len(uids)))
    if dry_run or not uids:
        src_session.close()
        return FolderMigration(source=folder.name, target=target, total=len(uids))

    dst.create_folder(target)
    existing = _existing_message_ids(dst, target)
    dst_session = dst.open(target, readonly=True)

    copied = skipped = failed = 0
    for index, uid in enumerate(uids, start=1):
        raw = src_session.fetch_raw(uid)
        if raw is None:
            failed += 1
        elif raw.message_id and raw.message_id in existing:
            skipped += 1
        elif dst_session.append(raw):
            copied += 1
            if raw.message_id:
                existing.add(raw.message_id)
        else:
            failed += 1

        if index % _PROGRESS_EVERY == 0 or index == len(uids):
            on_progress(
                Progress(
                    kind="message",
                    folder=folder.name,
                    current=index,
                    total=len(uids),
                    copied=copied,
                    skipped=skipped,
                    failed=failed,
                )
            )

    src_session.close()
    dst_session.close()
    return FolderMigration(
        source=folder.name,
        target=target,
        total=len(uids),
        copied=copied,
        skipped=skipped,
        failed=failed,
    )
