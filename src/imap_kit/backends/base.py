"""Абстракция почтового бэкенда (Protocol) + декларация возможностей.

``ImapBackend`` — единственная реализация сейчас. Абстракция позволяет добавить
позже Gmail API / POP3 / mbox за тем же API операций. Операции, которых бэкенд не
умеет, проверяются через ``BackendCapabilities`` и поднимают ``NotSupported``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from imap_kit.models import FolderInfo, MessageMeta, RawMessage, SearchQuery


@dataclass(frozen=True)
class BackendCapabilities:
    folders: bool
    flags: bool
    internal_date: bool
    uid_stable: bool
    server_search: bool


@runtime_checkable
class FolderSession(Protocol):
    """Открытая папка. UID — непрозрачные строки, их смысл знает только бэкенд."""

    info: FolderInfo
    uidvalidity: int | None

    def search(self, query: SearchQuery) -> list[str]:
        """UID писем, подходящих под критерий."""
        ...

    def fetch_meta(
        self,
        uids: Iterable[str],
        *,
        headers: tuple[str, ...] = (),
        want_size: bool = False,
        want_flags: bool = False,
        want_internal_date: bool = False,
        want_bodystructure: bool = False,
    ) -> Iterator[MessageMeta]:
        """Метаданные писем (без тела) батчами."""
        ...

    def fetch_raw(self, uid: str) -> RawMessage | None:
        """Полное письмо с флагами и датой доставки; None, если письмо исчезло."""
        ...

    def append(self, message: RawMessage) -> bool:
        """Добавить письмо в эту папку с сохранением флагов и internal_date."""
        ...

    def add_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None: ...

    def remove_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None: ...

    def expunge(self, uids: Iterable[str] | None = None) -> None:
        """Окончательно удалить письма, помеченные \\Deleted (по UID, если заданы)."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class MailboxBackend(Protocol):
    """Подключение к одному ящику."""

    capabilities: BackendCapabilities

    def folders(self) -> list[FolderInfo]:
        """Все выбираемые папки ящика."""
        ...

    def open(self, folder: FolderInfo | str, *, readonly: bool = True) -> FolderSession:
        """Открыть (SELECT) папку. readonly=True не меняет флаги \\Seen."""
        ...

    def create_folder(self, name: str) -> None:
        """Создать папку рекурсивно (idempotent)."""
        ...

    def close(self) -> None:
        """Закрыть соединение."""
        ...
