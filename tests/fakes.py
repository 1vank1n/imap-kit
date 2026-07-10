"""In-memory бэкенд для contract-тестов операций без реального IMAP-сервера."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

from imap_kit.backends.base import BackendCapabilities
from imap_kit.errors import FolderError
from imap_kit.models import FolderInfo, MessageMeta, RawMessage, SearchQuery


@dataclass
class FakeMessage:
    uid: str
    message_id: str | None = None
    flags: tuple[str, ...] = ()
    internal_date: datetime | None = None
    size: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    has_attachment: bool = False
    raw: bytes = b""
    deleted: bool = False


@dataclass
class FakeFolder:
    name: str
    uidvalidity: int = 1
    messages: list[FakeMessage] = field(default_factory=list)
    next_uid: int = 1
    delimiter: str = "/"
    fail_expunge: bool = False


class FakeFolderSession:
    def __init__(self, backend: FakeBackend, folder: FakeFolder, readonly: bool) -> None:
        self._backend = backend
        self._folder = folder
        self._readonly = readonly
        self.info = FolderInfo(
            name=folder.name, raw=folder.name, delimiter=folder.delimiter, selectable=True
        )
        self.uidvalidity: int | None = folder.uidvalidity

    def search(self, query: SearchQuery) -> list[str]:
        result: list[str] = []
        for msg in self._folder.messages:
            if query.since and (not msg.internal_date or msg.internal_date.date() < query.since):
                continue
            if query.before and (not msg.internal_date or msg.internal_date.date() >= query.before):
                continue
            result.append(msg.uid)
        return result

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
        wanted = set(uids)
        for msg in self._folder.messages:
            if msg.uid not in wanted:
                continue
            yield MessageMeta(
                uid=msg.uid,
                size=msg.size if want_size else 0,
                flags=msg.flags if want_flags else (),
                internal_date=msg.internal_date if want_internal_date else None,
                message_id=msg.message_id,
                headers={h: msg.headers.get(h, "") for h in headers},
                has_attachment=msg.has_attachment if want_bodystructure else False,
            )

    def fetch_raw(self, uid: str) -> RawMessage | None:
        for msg in self._folder.messages:
            if msg.uid == uid:
                return RawMessage(
                    raw=msg.raw,
                    flags=msg.flags,
                    internal_date=msg.internal_date,
                    message_id=msg.message_id,
                )
        return None

    def append(self, message: RawMessage) -> bool:
        uid = str(self._folder.next_uid)
        self._folder.next_uid += 1
        self._folder.messages.append(
            FakeMessage(
                uid=uid,
                message_id=message.message_id,
                flags=message.flags,
                internal_date=message.internal_date,
                size=len(message.raw),
                raw=message.raw,
            )
        )
        return True

    def add_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None:
        wanted, new = set(uids), set(flags)
        for msg in self._folder.messages:
            if msg.uid in wanted:
                msg.flags = tuple(set(msg.flags) | new)
                if r"\Deleted" in new:
                    msg.deleted = True

    def remove_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None:
        wanted, drop = set(uids), set(flags)
        for msg in self._folder.messages:
            if msg.uid in wanted:
                msg.flags = tuple(set(msg.flags) - drop)
                if r"\Deleted" in drop:
                    msg.deleted = False

    def expunge(self, uids: Iterable[str] | None = None) -> None:
        if self._folder.fail_expunge:
            raise FolderError("fake expunge failure")
        keep = [m for m in self._folder.messages if not m.deleted]
        self._folder.messages = keep

    def close(self) -> None:
        return None


class FakeBackend:
    def __init__(self, folders: list[FakeFolder]) -> None:
        self._folders = {f.name: f for f in folders}
        self.delimiter = "/"
        self.capabilities = BackendCapabilities(
            folders=True, flags=True, internal_date=True, uid_stable=True, server_search=True
        )

    def folders(self) -> list[FolderInfo]:
        return [
            FolderInfo(name=f.name, raw=f.name, delimiter=f.delimiter, selectable=True)
            for f in self._folders.values()
        ]

    def open(self, folder: FolderInfo | str, *, readonly: bool = True) -> FakeFolderSession:
        name = folder.name if isinstance(folder, FolderInfo) else folder
        if name not in self._folders:
            raise FolderError(f"нет папки {name}")
        return FakeFolderSession(self, self._folders[name], readonly)

    def create_folder(self, name: str) -> None:
        self._folders.setdefault(name, FakeFolder(name=name))

    def close(self) -> None:
        return None

    def folder(self, name: str) -> FakeFolder:
        return self._folders[name]


def message(
    uid: str,
    *,
    message_id: str | None = None,
    flags: tuple[str, ...] = (),
    internal_date: datetime | None = None,
    size: int = 100,
    headers: dict[str, str] | None = None,
    has_attachment: bool = False,
) -> FakeMessage:
    mid = message_id or f"<{uid}@test>"
    return FakeMessage(
        uid=uid,
        message_id=mid,
        flags=flags,
        internal_date=internal_date,
        size=size,
        headers=headers or {},
        has_attachment=has_attachment,
        raw=f"Message-ID: {mid}\r\n\r\nbody {uid}".encode(),
    )
