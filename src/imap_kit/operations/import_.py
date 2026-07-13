"""Операция import: загрузка локального бэкапа (.eml + сайдкар) обратно в ящик.

Обратная к backup. Флаги и дату доставки берём из index.jsonl (fallback — из
самого письма). Дедуп по Message-ID против целевой папки, поэтому повторный
запуск безопасен.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from imap_kit.backends.base import MailboxBackend
from imap_kit.errors import FolderError
from imap_kit.models import RawMessage, SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress

_MID_RE = re.compile(rb"^Message-ID:\s*(<[^>]+>)", re.I | re.M)


@dataclass(frozen=True)
class ImportResult:
    folder: str
    imported: int
    skipped: int
    failed: int


def _message_id(raw: bytes) -> str | None:
    match = _MID_RE.search(raw[:8192])
    return match.group(1).decode("ascii", "replace").strip() if match else None


def _load_sidecar(source: Path) -> dict[str, dict[str, Any]]:
    index_path = source / "index.jsonl"
    meta: dict[str, dict[str, Any]] = {}
    if not index_path.exists():
        return meta
    for line in index_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        uid = str(record.get("uid") or "")
        if uid:
            meta[uid] = record
    return meta


def import_messages(
    backend: MailboxBackend,
    source: Path | str,
    *,
    folder: str,
    on_progress: ProgressHook = null_progress,
) -> ImportResult:
    """Загрузить письма из каталога backup (source) в папку folder ящика."""
    source_path = Path(source)
    if not source_path.is_dir():
        raise FolderError(f"Каталог бэкапа не найден: {source_path}")

    sidecar = _load_sidecar(source_path)
    backend.create_folder(folder)
    session = backend.open(folder, readonly=True)
    existing = {
        meta.message_id
        for meta in session.fetch_meta(session.search(SearchQuery()), headers=("Message-ID",))
        if meta.message_id
    }

    eml_files = sorted(source_path.glob("*.eml"))
    on_progress(Progress(kind="folder-start", folder=folder, total=len(eml_files)))
    imported = skipped = failed = 0
    for path in eml_files:
        raw = path.read_bytes()
        meta = sidecar.get(path.stem, {})
        message_id = meta.get("message_id") or _message_id(raw)
        if message_id and message_id in existing:
            skipped += 1
            continue
        message = RawMessage(
            raw=raw,
            flags=tuple(meta.get("flags") or ()),
            internal_date=_parse_iso(meta.get("internal_date")),
            message_id=message_id,
        )
        if session.append(message):
            imported += 1
            if message_id:
                existing.add(message_id)
        else:
            failed += 1

    session.close()
    return ImportResult(folder=folder, imported=imported, skipped=skipped, failed=failed)


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None
