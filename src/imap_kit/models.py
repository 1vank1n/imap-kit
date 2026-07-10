"""Доменные модели, общие для всех бэкендов и операций.

Модели описаны в почтовых терминах (папка, письмо, флаги, дата доставки), а не в
терминах IMAP-протокола, чтобы позже к тому же API можно было подключить другие
бэкенды (Gmail API, POP3, локальный mbox/Maildir).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class FolderInfo:
    """Папка ящика.

    name — человекочитаемое Unicode-имя («Отправленные»);
    raw — идентификатор в кодировке бэкенда (для IMAP — Modified UTF-7);
    delimiter — разделитель уровней иерархии ("/" или ".").
    """

    name: str
    raw: str
    delimiter: str
    selectable: bool = True


@dataclass(frozen=True)
class SearchQuery:
    """Критерий отбора писем в папке. Пустой запрос означает «все письма».

    since — письма с датой доставки не раньше указанной (IMAP SEARCH SINCE);
    before — письма строго раньше указанной даты (IMAP SEARCH BEFORE).
    """

    since: date | None = None
    before: date | None = None


@dataclass(frozen=True)
class MessageMeta:
    """Метаданные письма без тела (для аудита, планов чистки, дедупа)."""

    uid: str
    size: int = 0
    flags: tuple[str, ...] = ()
    internal_date: datetime | None = None
    message_id: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    has_attachment: bool = False


@dataclass(frozen=True)
class RawMessage:
    """Полное письмо: сырые RFC822-байты + метаданные для точного APPEND."""

    raw: bytes
    flags: tuple[str, ...] = ()
    internal_date: datetime | None = None
    message_id: str | None = None
