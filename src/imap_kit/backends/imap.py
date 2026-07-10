"""IMAP-реализация бэкенда (единственная сейчас).

Инкапсулирует всё, что в прототипе было размазано по скриптам: IMAP4_SSL,
_MAXLINE, Modified UTF-7 для имён папок, разбор ответов LIST/FETCH, UID-операции,
свёртку UID в диапазоны для UID EXPUNGE.
"""

from __future__ import annotations

import contextlib
import imaplib
import re
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from typing import Self

from imap_kit.backends import imap_utf7 as utf7
from imap_kit.backends.base import BackendCapabilities
from imap_kit.errors import (
    AuthenticationError,
    BackendConnectionError,
    FolderError,
)
from imap_kit.models import FolderInfo, MessageMeta, RawMessage, SearchQuery
from imap_kit.utils import compact_uid_ranges, imap_date

# Некоторые серверы присылают очень длинные строки (напр. большие BODYSTRUCTURE).
imaplib._MAXLINE = 50_000_000  # type: ignore[attr-defined]

_FETCH_BATCH = 500
_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.*)')
_HEADER_PARSER = BytesParser(policy=policy.default)


def _search_int(pattern: bytes, data: bytes) -> int | None:
    match = re.search(pattern, data)
    return int(match.group(1)) if match else None


def _parse_flags(meta: bytes) -> tuple[str, ...]:
    match = re.search(rb"FLAGS \(([^)]*)\)", meta)
    if not match:
        return ()
    return tuple(
        token.decode("ascii", "replace")
        for token in match.group(1).split()
        if token.lower() != rb"\recent"
    )


def _parse_internal_date(meta: bytes) -> datetime | None:
    try:
        struct = imaplib.Internaldate2tuple(meta)
    except ValueError, imaplib.IMAP4.error:
        return None
    if not struct:
        return None
    return datetime.fromtimestamp(time.mktime(struct), tz=UTC)


def _bodystructure_has_attachment(meta: bytes) -> bool:
    lower = meta.lower()
    return (
        b"attachment" in lower
        or b"filename" in lower
        or re.search(rb'[" ]name[" ]', lower) is not None
    )


def _message_id_from_raw(raw: bytes) -> str | None:
    match = re.search(rb"^Message-ID:\s*(<[^>]+>)", raw[:8192], re.I | re.M)
    return match.group(1).decode("ascii", "replace").strip() if match else None


def _iter_fetch_items(resp: list[object]) -> Iterator[tuple[bytes, bytes | None]]:
    """Разложить ответ FETCH на (meta, payload). payload = тело литерала или None."""
    for item in resp:
        if isinstance(item, tuple):
            meta, payload = item[0], item[1]
        elif isinstance(item, bytes | bytearray):
            meta, payload = bytes(item), None
        else:
            continue
        if meta and re.search(rb"\bUID\s+\d+", meta):
            yield meta, payload


class ImapFolderSession:
    """Открытая IMAP-папка. Все операции идут по UID (стабильны в пределах UIDVALIDITY)."""

    def __init__(
        self,
        conn: imaplib.IMAP4,
        info: FolderInfo,
        uidvalidity: int | None,
        uidplus: bool,
    ) -> None:
        self._conn = conn
        self.info = info
        self.uidvalidity = uidvalidity
        self._uidplus = uidplus

    def search(self, query: SearchQuery) -> list[str]:
        criteria: list[str] = []
        if query.since is not None:
            criteria += ["SINCE", imap_date(query.since)]
        if query.before is not None:
            criteria += ["BEFORE", imap_date(query.before)]
        if not criteria:
            criteria = ["ALL"]
        typ, data = self._conn.uid("SEARCH", *criteria)
        if typ != "OK" or not data or not data[0]:
            return []
        return [uid.decode("ascii") for uid in data[0].split()]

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
        uid_list = list(uids)
        if not uid_list:
            return
        parts = ["UID"]
        if want_size:
            parts.append("RFC822.SIZE")
        if want_flags:
            parts.append("FLAGS")
        if want_internal_date:
            parts.append("INTERNALDATE")
        if want_bodystructure:
            parts.append("BODYSTRUCTURE")
        if headers:
            parts.append(f"BODY.PEEK[HEADER.FIELDS ({' '.join(headers)})]")
        query = f"({' '.join(parts)})"

        for start in range(0, len(uid_list), _FETCH_BATCH):
            batch = uid_list[start : start + _FETCH_BATCH]
            typ, resp = self._conn.uid("FETCH", ",".join(batch), query)
            if typ != "OK":
                continue
            for meta, payload in _iter_fetch_items(resp):
                uid = _search_int(rb"\bUID\s+(\d+)", meta)
                if uid is None:
                    continue
                hdrs, mid = _headers_from_payload(payload, headers)
                yield MessageMeta(
                    uid=str(uid),
                    size=_search_int(rb"RFC822\.SIZE\s+(\d+)", meta) or 0,
                    flags=_parse_flags(meta) if want_flags else (),
                    internal_date=_parse_internal_date(meta) if want_internal_date else None,
                    message_id=mid,
                    headers=hdrs,
                    has_attachment=_bodystructure_has_attachment(meta)
                    if want_bodystructure
                    else False,
                )

    def fetch_raw(self, uid: str) -> RawMessage | None:
        typ, data = self._conn.uid("FETCH", uid, "(FLAGS INTERNALDATE BODY.PEEK[])")
        if typ != "OK" or not data or not isinstance(data[0], tuple):
            return None
        meta, raw = data[0][0], data[0][1]
        return RawMessage(
            raw=raw,
            flags=_parse_flags(meta),
            internal_date=_parse_internal_date(meta),
            message_id=_message_id_from_raw(raw),
        )

    def append(self, message: RawMessage) -> bool:
        kept = [flag for flag in message.flags if flag.lower() != r"\recent"]
        flag_str = " ".join(kept) if kept else None
        date_time = message.internal_date.timestamp() if message.internal_date else None
        typ, _ = self._conn.append(f'"{self.info.raw}"', flag_str, date_time, message.raw)
        return typ == "OK"

    def add_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None:
        self._store(uids, "+FLAGS.SILENT", flags)

    def remove_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None:
        self._store(uids, "-FLAGS.SILENT", flags)

    def _store(self, uids: Iterable[str], item: str, flags: Iterable[str]) -> None:
        uid_set = compact_uid_ranges(uids)
        if not uid_set:
            return
        flag_str = f"({' '.join(flags)})"
        typ, _ = self._conn.uid("STORE", uid_set, item, flag_str)
        if typ != "OK":
            raise FolderError(f"UID STORE {item} не выполнен для «{self.info.name}»")

    def expunge(self, uids: Iterable[str] | None = None) -> None:
        if uids is not None and self._uidplus:
            uid_set = compact_uid_ranges(uids)
            if not uid_set:
                return
            typ, _ = self._conn.uid("EXPUNGE", uid_set)
        else:
            typ, _ = self._conn.expunge()
        if typ != "OK":
            raise FolderError(f"EXPUNGE не выполнен для «{self.info.name}»")

    def close(self) -> None:
        # Соединением владеет бэкенд; сессия ничего не закрывает и не делает
        # неявный EXPUNGE. Следующий open() просто выберет другую папку.
        return None


def _headers_from_payload(
    payload: bytes | None, wanted: tuple[str, ...]
) -> tuple[dict[str, str], str | None]:
    if not payload:
        return {}, None
    message = _HEADER_PARSER.parsebytes(payload)
    headers = {name: str(message.get(name) or "") for name in wanted}
    message_id = str(message.get("Message-ID") or "") or None
    return headers, message_id


class ImapBackend:
    """Подключение к одному IMAP-ящику (реализация ``MailboxBackend``)."""

    def __init__(self, conn: imaplib.IMAP4) -> None:
        self._conn = conn
        self._delimiter = "/"
        self._uidplus = "UIDPLUS" in getattr(conn, "capabilities", ())
        self.capabilities = BackendCapabilities(
            folders=True,
            flags=True,
            internal_date=True,
            uid_stable=True,
            server_search=True,
        )

    @classmethod
    def connect(
        cls,
        *,
        host: str,
        user: str,
        password: str,
        port: int = 993,
        timeout: float = 300,
        ssl: bool = True,
    ) -> Self:
        try:
            if ssl:
                conn: imaplib.IMAP4 = imaplib.IMAP4_SSL(host, port, timeout=timeout)
            else:
                conn = imaplib.IMAP4(host, port, timeout=timeout)
        except (TimeoutError, OSError) as exc:
            raise BackendConnectionError(f"Не удалось подключиться к {host}:{port}: {exc}") from exc
        try:
            conn.login(user, password)
        except imaplib.IMAP4.error as exc:
            raise AuthenticationError(f"Сервер отклонил вход для {user}: {exc}") from exc
        return cls(conn)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @property
    def delimiter(self) -> str:
        return self._delimiter

    def folders(self) -> list[FolderInfo]:
        typ, data = self._conn.list()
        if typ != "OK":
            return []
        result: list[FolderInfo] = []
        for line in data:
            if isinstance(line, bytes):
                text = line.decode("utf-8", "surrogateescape")
            elif isinstance(line, str):
                text = line
            else:
                continue
            match = _LIST_RE.match(text)
            if not match:
                continue
            flags = match.group("flags")
            delim = match.group("delim").strip('"')
            raw = match.group("name").strip()
            if raw.startswith('"') and raw.endswith('"'):
                raw = raw[1:-1]
            if delim and delim != "NIL":
                self._delimiter = delim
            if "\\Noselect" in flags or "\\NonExistent" in flags:
                continue
            result.append(
                FolderInfo(
                    name=utf7.decode(raw),
                    raw=raw,
                    delimiter=delim if delim != "NIL" else "/",
                    selectable=True,
                )
            )
        return result

    def open(self, folder: FolderInfo | str, *, readonly: bool = True) -> ImapFolderSession:
        if isinstance(folder, FolderInfo):
            raw, human, delim = folder.raw, folder.name, folder.delimiter
        else:
            human, raw, delim = folder, utf7.encode(folder), self._delimiter
        typ, _ = self._conn.select(f'"{raw}"', readonly=readonly)
        if typ != "OK":
            raise FolderError(f"Не удалось открыть папку «{human}»")
        info = FolderInfo(name=human, raw=raw, delimiter=delim, selectable=True)
        return ImapFolderSession(self._conn, info, self._read_uidvalidity(), self._uidplus)

    def create_folder(self, name: str) -> None:
        if name.upper() == "INBOX":
            return
        parts = name.split(self._delimiter) if self._delimiter else [name]
        current = ""
        for part in parts:
            current = part if not current else current + self._delimiter + part
            with contextlib.suppress(imaplib.IMAP4.error):
                self._conn.create(f'"{utf7.encode(current)}"')
        with contextlib.suppress(imaplib.IMAP4.error):
            self._conn.subscribe(f'"{utf7.encode(name)}"')

    def close(self) -> None:
        with contextlib.suppress(imaplib.IMAP4.error, OSError):
            self._conn.logout()

    def _read_uidvalidity(self) -> int | None:
        typ, data = self._conn.response("UIDVALIDITY")
        if typ == "OK" and data and data[0]:
            try:
                return int(data[0])
            except TypeError, ValueError:
                return None
        return None
