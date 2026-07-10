"""Разбор заголовков писем (backend-нейтральный): адреса, темы, признаки рассылок."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from email.utils import getaddresses, parsedate_to_datetime


def addresses_from_header(value: str | None) -> list[str]:
    """Все email-адреса из заголовка, в нижнем регистре, без дубликатов порядка."""
    return [
        addr.lower().strip() for _name, addr in getaddresses([value or ""]) if addr and "@" in addr
    ]


def sender_from_header(value: str | None) -> tuple[str, str, str]:
    """Из заголовка From вернуть (display_name, address, domain)."""
    parsed = getaddresses([value or ""])
    if not parsed:
        return "", "", ""
    name, address = parsed[0]
    address = address.lower().strip()
    domain = address.rsplit("@", 1)[1] if "@" in address else ""
    return name.strip(), address, domain


def _addresses_in(headers: Mapping[str, str], fields: tuple[str, ...]) -> list[str]:
    found: set[str] = set()
    for field_name in fields:
        found.update(addresses_from_header(headers.get(field_name)))
    return sorted(found)


def message_participants(headers: Mapping[str, str]) -> list[str]:
    return _addresses_in(headers, ("From", "To", "Cc", "Bcc"))


def message_recipients(headers: Mapping[str, str]) -> list[str]:
    return _addresses_in(headers, ("To", "Cc", "Bcc"))


def message_to(headers: Mapping[str, str]) -> list[str]:
    return _addresses_in(headers, ("To",))


def normalize_subject(value: str | None) -> str:
    """Нормализовать тему для группировки: убрать Re/Fwd, [теги], числа -> 0000."""
    subject = re.sub(r"\s+", " ", value or "").strip()
    subject = re.sub(r"^((re|fw|fwd|ответ):\s*)+", "", subject, flags=re.I)
    subject = re.sub(r"^\[[^\]]+\]\s*", "", subject)
    subject = re.sub(r"\b\d{4,}\b", "0000", subject)
    return subject[:140]


_AUTOMATED_SENDER_RE = re.compile(r"(no-?reply|newsletter|notification|notify|robot|mailer)")
_BULK_SUBJECT_RE = re.compile(r"(unsubscribe|отпис|рассылк|newsletter|digest|дайджест)")


def bulk_reasons(headers: Mapping[str, str], sender: str, subject: str) -> list[str]:
    """Признаки того, что письмо — рассылка/уведомление (для аудита кандидатов)."""
    reasons: list[str] = []
    if headers.get("List-ID"):
        reasons.append("List-ID")
    if headers.get("List-Unsubscribe"):
        reasons.append("List-Unsubscribe")
    if (headers.get("Precedence") or "").lower() in {"bulk", "junk", "list"}:
        reasons.append("Precedence")
    if (headers.get("Auto-Submitted") or "").lower() not in {"", "no"}:
        reasons.append("Auto-Submitted")
    if _AUTOMATED_SENDER_RE.search(sender.lower()):
        reasons.append("automated sender")
    if _BULK_SUBJECT_RE.search(subject.lower()):
        reasons.append("bulk subject")
    return reasons


def parse_header_datetime(value: str | None) -> datetime | None:
    """Заголовок Date -> naive UTC datetime (или None, если не разобрать)."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except TypeError, ValueError, IndexError, OverflowError:
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def parse_header_date(value: str | None) -> date | None:
    """Заголовок Date -> date (или None)."""
    parsed = parse_header_datetime(value)
    return parsed.date() if parsed else None
