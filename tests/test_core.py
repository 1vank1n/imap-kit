"""Unit-тесты leaf-модулей: UTF-7, utils, mailtext."""

from __future__ import annotations

from datetime import date

import pytest

from imap_kit.backends import imap_utf7
from imap_kit.mailtext import (
    bulk_reasons,
    normalize_subject,
    parse_header_date,
    sender_from_header,
)
from imap_kit.utils import (
    compact_uid_ranges,
    cutoff_by_years,
    fmt_duration,
    human_size,
    parse_user_date,
)


@pytest.mark.parametrize(
    "value",
    ["INBOX", "Отправленные", "[Gmail]/Отправленные", "Папка & спам", "a/b/c"],
)
def test_utf7_roundtrip(value: str) -> None:
    assert imap_utf7.decode(imap_utf7.encode(value)) == value


def test_utf7_known_encoding() -> None:
    # Пробел кодируется как есть, кириллица — в &...- (RFC 3501).
    assert imap_utf7.encode("Sent") == "Sent"
    assert imap_utf7.decode("&BB0-") == "Н"


def test_human_size() -> None:
    assert human_size(0) == "0.00 B"
    assert human_size(1536) == "1.50 KB"
    assert human_size(1024 * 1024) == "1.00 MB"


def test_fmt_duration() -> None:
    assert fmt_duration(65) == "1:05"
    assert fmt_duration(3725) == "1:02:05"


def test_compact_uid_ranges() -> None:
    assert compact_uid_ranges([]) == ""
    assert compact_uid_ranges(["1", "2", "3", "5", "9", "10"]) == "1:3,5,9:10"
    assert compact_uid_ranges(["10", "1"]) == "1,10"


def test_cutoff_by_years_leap() -> None:
    assert cutoff_by_years(1, date(2024, 2, 29)) == date(2023, 2, 28)
    assert cutoff_by_years(2, date(2026, 7, 10)) == date(2024, 7, 10)


def test_parse_user_date() -> None:
    assert parse_user_date("31.01.2024") == date(2024, 1, 31)
    assert parse_user_date("2024-01-31") == date(2024, 1, 31)
    with pytest.raises(ValueError):
        parse_user_date("нет такой даты")


def test_normalize_subject() -> None:
    assert normalize_subject("Re: [list] Заказ 123456") == "Заказ 0000"
    assert normalize_subject("  Fwd:  Fwd: тема ") == "тема"


def test_sender_from_header() -> None:
    parsed = sender_from_header("Иван <IVAN@Example.COM>")
    assert parsed == ("Иван", "ivan@example.com", "example.com")
    assert sender_from_header(None) == ("", "", "")


def test_bulk_reasons() -> None:
    reasons = bulk_reasons(
        {"List-ID": "<news.example.com>"}, "no-reply@example.com", "Newsletter выпуск"
    )
    assert "List-ID" in reasons
    assert "automated sender" in reasons
    assert "bulk subject" in reasons
    assert bulk_reasons({}, "human@example.com", "Привет") == []


def test_parse_header_date() -> None:
    assert parse_header_date("Tue, 01 Jan 2019 00:00:00 +0000") == date(2019, 1, 1)
    assert parse_header_date("мусор") is None
    assert parse_header_date(None) is None
