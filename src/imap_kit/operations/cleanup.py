"""Операция cleanup: двухфазная чистка (план -> применение).

plan_cleanup ничего не удаляет — только строит список кандидатов. apply_cleanup
требует явного confirm, помечает письма \\Deleted по UID и делает UID EXPUNGE с
откатом при неудаче. UIDVALIDITY сверяется, чтобы не удалить не те письма, если
план строился в другом сеансе.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from imap_kit.backends.base import MailboxBackend
from imap_kit.errors import ConfirmationRequired, UidValidityChanged
from imap_kit.mailtext import (
    addresses_from_header,
    parse_header_date,
    sender_from_header,
)
from imap_kit.models import SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress
from imap_kit.utils import human_size

_HEADERS = ("From", "To", "Cc", "Bcc", "Subject", "Date", "Message-ID")
ExcludeScope = str  # "participants" | "recipients" | "to" | "sender"

_CSV_FIELDS = [
    "uid",
    "folder",
    "uidvalidity",
    "sender",
    "sender_name",
    "date",
    "subject",
    "message_id",
    "size_bytes",
    "size_human",
    "has_attachment",
    "to",
    "participants",
    "recipients",
    "reasons",
]


@dataclass(frozen=True)
class CleanupCandidate:
    uid: str
    folder: str
    uidvalidity: int | None
    sender: str
    sender_name: str
    date: str
    subject: str
    message_id: str
    size_bytes: int
    has_attachment: bool
    to: list[str] = field(default_factory=list)
    participants: list[str] = field(default_factory=list)
    recipients: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def size_human(self) -> str:
        return human_size(self.size_bytes)


@dataclass
class CleanupPlan:
    folder: str
    uidvalidity: int | None
    candidates: list[CleanupCandidate] = field(default_factory=list)
    scanned: int = 0
    excluded_count: int = 0
    excluded_size: int = 0

    @property
    def total_size(self) -> int:
        return sum(c.size_bytes for c in self.candidates)


@dataclass(frozen=True)
class CleanupResult:
    folder: str
    marked: int
    expunged: int


def _addresses_by_scope(headers: dict[str, str], scope: ExcludeScope) -> set[str]:
    if scope == "sender":
        _, sender, _ = sender_from_header(headers.get("From"))
        return {sender} if sender else set()
    if scope == "to":
        return set(addresses_from_header(headers.get("To")))
    fields = ("To", "Cc", "Bcc") if scope == "recipients" else ("From", "To", "Cc", "Bcc")
    found: set[str] = set()
    for name in fields:
        found.update(addresses_from_header(headers.get(name)))
    return found


def _reasons(
    *,
    has_attachment: bool,
    msg_date: date | None,
    size: int,
    with_attachments: bool,
    older_than: date | None,
    min_bytes: int,
) -> list[str]:
    """Кандидат проходит, если удовлетворяет ВСЕМ заданным фильтрам (AND)."""
    reasons: list[str] = []
    if older_than is not None:
        if msg_date is None or msg_date >= older_than:
            return []
        reasons.append(f"older_than_{older_than.isoformat()}")
    if with_attachments:
        if not has_attachment:
            return []
        reasons.append("has_attachments")
    if min_bytes:
        if size < min_bytes:
            return []
        reasons.append(f"larger_than_{min_bytes // (1024 * 1024)}mb")
    return reasons


def plan_cleanup(
    backend: MailboxBackend,
    folder: str,
    *,
    with_attachments: bool = False,
    older_than: date | None = None,
    min_size_mb: float = 0,
    exclude_emails: Iterable[str] = (),
    exclude_scope: ExcludeScope = "participants",
    on_progress: ProgressHook = null_progress,
) -> CleanupPlan:
    """Построить план чистки (кандидаты на удаление). Ничего не удаляет.

    Нужен хотя бы один фильтр: with_attachments, older_than или min_size_mb.
    """
    if not (with_attachments or older_than or min_size_mb):
        raise ValueError(
            "Не задан ни один фильтр чистки (--with-attachments / --older-than-* / --min-size-mb)"
        )

    exclude = {e.lower() for e in exclude_emails}
    min_bytes = int(min_size_mb * 1024 * 1024)
    session = backend.open(folder, readonly=True)
    uids = session.search(SearchQuery())

    plan = CleanupPlan(folder=folder, uidvalidity=session.uidvalidity)
    for scanned, meta in enumerate(
        session.fetch_meta(
            uids,
            headers=_HEADERS,
            want_size=True,
            want_internal_date=True,
            want_bodystructure=True,
        ),
        start=1,
    ):
        headers = meta.headers
        msg_date = parse_header_date(headers.get("Date")) or (
            meta.internal_date.date() if meta.internal_date else None
        )
        reasons = _reasons(
            has_attachment=meta.has_attachment,
            msg_date=msg_date,
            size=meta.size,
            with_attachments=with_attachments,
            older_than=older_than,
            min_bytes=min_bytes,
        )
        if not reasons:
            continue

        if exclude and (_addresses_by_scope(headers, exclude_scope) & exclude):
            plan.excluded_count += 1
            plan.excluded_size += meta.size
            continue

        name, sender, _ = sender_from_header(headers.get("From"))
        plan.candidates.append(
            CleanupCandidate(
                uid=meta.uid,
                folder=folder,
                uidvalidity=session.uidvalidity,
                sender=sender,
                sender_name=name,
                date=msg_date.isoformat() if msg_date else "",
                subject=str(headers.get("Subject") or "").replace("\r", " ").replace("\n", " "),
                message_id=str(headers.get("Message-ID") or ""),
                size_bytes=meta.size,
                has_attachment=meta.has_attachment,
                to=addresses_from_header(headers.get("To")),
                participants=sorted(_addresses_by_scope(headers, "participants")),
                recipients=sorted(_addresses_by_scope(headers, "recipients")),
                reasons=reasons,
            )
        )
        if scanned % 1000 == 0:
            on_progress(Progress(kind="message", folder=folder, current=scanned, total=len(uids)))

    plan.scanned = len(uids)
    session.close()
    return plan


def apply_cleanup(
    backend: MailboxBackend,
    plan: CleanupPlan,
    *,
    confirm: bool = False,
    expunge: bool = True,
    max_delete: int | None = None,
    on_progress: ProgressHook = null_progress,
) -> CleanupResult:
    """Удалить письма из плана. Требует confirm=True (guardrail)."""
    if not confirm:
        raise ConfirmationRequired(
            "Удаление не подтверждено. Передайте confirm=True (CLI: --confirm DELETE)."
        )
    uids = [c.uid for c in plan.candidates]
    if not uids:
        return CleanupResult(folder=plan.folder, marked=0, expunged=0)
    if max_delete is not None and len(uids) > max_delete:
        raise ConfirmationRequired(
            f"Кандидатов {len(uids)} > лимита --max-delete {max_delete}. Удаление остановлено."
        )

    session = backend.open(plan.folder, readonly=False)
    if plan.uidvalidity is not None and session.uidvalidity != plan.uidvalidity:
        session.close()
        raise UidValidityChanged(
            f"UIDVALIDITY папки «{plan.folder}» изменился "
            f"({plan.uidvalidity} -> {session.uidvalidity}); UID устарели, удаление отменено."
        )

    session.add_flags(uids, [r"\Deleted"])
    on_progress(Progress(kind="info", folder=plan.folder, current=len(uids), message="marked"))
    if not expunge:
        session.close()
        return CleanupResult(folder=plan.folder, marked=len(uids), expunged=0)

    try:
        session.expunge(uids)
    except Exception:
        session.remove_flags(uids, [r"\Deleted"])
        session.close()
        raise
    session.close()
    return CleanupResult(folder=plan.folder, marked=len(uids), expunged=len(uids))


def write_plan_csv(plan: CleanupPlan, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        for c in plan.candidates:
            writer.writerow(
                {
                    "uid": c.uid,
                    "folder": c.folder,
                    "uidvalidity": c.uidvalidity if c.uidvalidity is not None else "",
                    "sender": c.sender,
                    "sender_name": c.sender_name,
                    "date": c.date,
                    "subject": c.subject,
                    "message_id": c.message_id,
                    "size_bytes": c.size_bytes,
                    "size_human": c.size_human,
                    "has_attachment": "yes" if c.has_attachment else "no",
                    "to": " ".join(c.to),
                    "participants": " ".join(c.participants),
                    "recipients": " ".join(c.recipients),
                    "reasons": "; ".join(c.reasons),
                }
            )


def read_plan_csv(path: Path) -> CleanupPlan:
    """Прочитать план из CSV. Все строки должны относиться к одной папке."""
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError(f"Пустой план: {path}")

    folders = {row["folder"] for row in rows}
    if len(folders) != 1:
        raise ValueError(f"План содержит несколько папок ({folders}); apply поддерживает одну.")
    folder = folders.pop()
    uidvalidity_raw = rows[0].get("uidvalidity") or ""
    uidvalidity = int(uidvalidity_raw) if uidvalidity_raw else None

    candidates = [
        CleanupCandidate(
            uid=row["uid"],
            folder=folder,
            uidvalidity=uidvalidity,
            sender=row.get("sender", ""),
            sender_name=row.get("sender_name", ""),
            date=row.get("date", ""),
            subject=row.get("subject", ""),
            message_id=row.get("message_id", ""),
            size_bytes=int(row.get("size_bytes") or 0),
            has_attachment=row.get("has_attachment") == "yes",
            reasons=[r for r in (row.get("reasons") or "").split("; ") if r],
        )
        for row in rows
    ]
    return CleanupPlan(
        folder=folder,
        uidvalidity=uidvalidity,
        candidates=candidates,
        scanned=len(candidates),
    )
