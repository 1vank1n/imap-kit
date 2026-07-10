"""Операция backup: экспорт папок в локальные .eml + JSONL-сайдкар метаданных.

Сайдкар (index.jsonl рядом с письмами) хранит uid, uidvalidity, message-id, дату
доставки и флаги — то, чего нет в самом .eml, — чтобы бэкап был lossless и годился
для будущего import. Инкрементально: повторный запуск дописывает только новое
(дедуп по Message-ID). Это же — guardrail «бэкап перед чисткой».
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from imap_kit.backends.base import MailboxBackend
from imap_kit.errors import FolderError
from imap_kit.models import FolderInfo, SearchQuery
from imap_kit.operations.migrate import DEFAULT_SKIP
from imap_kit.progress import Progress, ProgressHook, null_progress

_INDEX = "index.jsonl"
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class FolderBackup:
    folder: str
    exported: int
    skipped: int


@dataclass(frozen=True)
class BackupResult:
    path: str
    folders: list[FolderBackup]

    @property
    def total_exported(self) -> int:
        return sum(f.exported for f in self.folders)

    @property
    def total_skipped(self) -> int:
        return sum(f.skipped for f in self.folders)


def _sanitize(part: str) -> str:
    return _UNSAFE.sub("_", part).strip() or "_"


def _folder_dir(dest: Path, folder_name: str, delimiter: str) -> Path:
    parts = folder_name.split(delimiter) if delimiter else [folder_name]
    return dest.joinpath(*[_sanitize(p) for p in parts])


def _existing_keys(index_path: Path) -> set[str]:
    if not index_path.exists():
        return set()
    keys: set[str] = set()
    for line in index_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = record.get("message_id") or record.get("uid")
        if key:
            keys.add(key)
    return keys


def backup(
    backend: MailboxBackend,
    dest: Path | str,
    *,
    folder: str | None = None,
    skip: tuple[str, ...] = DEFAULT_SKIP,
    on_progress: ProgressHook = null_progress,
) -> BackupResult:
    """Выгрузить папку (или все папки) в dest как .eml + index.jsonl.

    folder — конкретная папка; None — все (кроме служебных из skip).
    Инкрементально: уже выгруженные письма (по Message-ID) пропускаются.
    """
    dest_path = Path(dest)
    targets = [f for f in backend.folders() if folder is None or f.name == folder]
    if folder is not None and not targets:
        raise FolderError(f"Папка «{folder}» не найдена")
    skip_set = {s.lower() for s in skip} if folder is None else set()

    results: list[FolderBackup] = []
    for info in targets:
        if info.name.lower() in skip_set:
            continue
        results.append(_backup_folder(backend, info, dest_path, on_progress))
    return BackupResult(path=str(dest_path), folders=results)


def _backup_folder(
    backend: MailboxBackend,
    folder: FolderInfo,
    dest: Path,
    on_progress: ProgressHook,
) -> FolderBackup:
    session = backend.open(folder, readonly=True)
    folder_dir = _folder_dir(dest, folder.name, folder.delimiter)
    folder_dir.mkdir(parents=True, exist_ok=True)
    index_path = folder_dir / _INDEX
    seen = _existing_keys(index_path)

    uids = session.search(SearchQuery())
    on_progress(Progress(kind="folder-start", folder=folder.name, total=len(uids)))
    exported = skipped = 0
    with index_path.open("a", encoding="utf-8") as index:
        for uid in uids:
            raw = session.fetch_raw(uid)
            if raw is None:
                continue
            key = raw.message_id or uid
            if key in seen:
                skipped += 1
                continue
            (folder_dir / f"{uid}.eml").write_bytes(raw.raw)
            record = {
                "uid": uid,
                "uidvalidity": session.uidvalidity,
                "message_id": raw.message_id,
                "internal_date": raw.internal_date.isoformat() if raw.internal_date else None,
                "flags": list(raw.flags),
                "size": len(raw.raw),
            }
            index.write(json.dumps(record, ensure_ascii=False) + "\n")
            seen.add(key)
            exported += 1

    session.close()
    on_progress(Progress(kind="folder-done", folder=folder.name, current=exported, seen_bytes=0))
    return FolderBackup(folder=folder.name, exported=exported, skipped=skipped)
