"""Мелкие backend-нейтральные утилиты: форматирование, даты, UID-диапазоны."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta

_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def human_size(size: float) -> str:
    """Человекочитаемый размер: 1536 -> '1.50 KB'."""
    value = float(size)
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} {_UNITS[-1]}"


def fmt_duration(seconds: float) -> str:
    """Длительность: 3725 -> '1:02:05', 65 -> '1:05'."""
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:d}:{secs:02d}"


_DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y")


def parse_user_date(value: str) -> date:
    """Разобрать дату из ввода пользователя (31.01.2024 / 2024-01-31 / 31-Jan-2024)."""
    text = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Не понял дату {value!r}. Используйте формат 31.01.2024 или 2024-01-31.")


def imap_date(value: date) -> str:
    """Дата в формате IMAP SEARCH (01-Feb-2024)."""
    return value.strftime("%d-%b-%Y")


def cutoff_by_years(years: int, today: date | None = None) -> date:
    """Дата отсечки «N лет назад» с корректной обработкой 29 февраля."""
    base = today or date.today()
    try:
        return base.replace(year=base.year - years)
    except ValueError:
        return base.replace(year=base.year - years, day=28)


def since_after(after: date) -> date:
    """Для «строго новее даты X» вернуть дату X+1 (IMAP SEARCH SINCE включает границу)."""
    return after + timedelta(days=1)


def compact_uid_ranges(uids: Iterable[str]) -> str:
    """Свернуть UID в компактные диапазоны: {1,2,3,5} -> '1:3,5'. Пусто -> ''."""
    nums = sorted({int(u) for u in uids})
    if not nums:
        return ""
    ranges: list[str] = []
    start = prev = nums[0]
    for num in nums[1:]:
        if num == prev + 1:
            prev = num
            continue
        ranges.append(f"{start}:{prev}" if start != prev else str(start))
        start = prev = num
    ranges.append(f"{start}:{prev}" if start != prev else str(start))
    return ",".join(ranges)
