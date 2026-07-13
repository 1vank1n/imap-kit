"""Реестр операций и кодов выхода — общий для CLI (`describe`) и web-API.

Нейтральный модуль без сторонних зависимостей: его импортируют и cli, и web.
"""

from __future__ import annotations

from typing import Any

from imap_kit import __version__

OPERATIONS: list[dict[str, Any]] = [
    {"name": "size", "summary": "Размер ящика по папкам", "read_only": True, "destructive": False},
    {"name": "audit", "summary": "CSV-аудит папки", "read_only": True, "destructive": False},
    {
        "name": "backup",
        "summary": "Экспорт папок в .eml + JSONL-сайдкар",
        "read_only": True,
        "destructive": False,
        "notes": "инкрементально; бэкап перед чисткой",
    },
    {
        "name": "import",
        "summary": "Загрузка бэкапа (.eml + сайдкар) в папку",
        "destructive": False,
        "notes": "дедуп по Message-ID; обратная к backup",
    },
    {
        "name": "migrate",
        "summary": "Перенос папок между ящиками",
        "destructive": False,
        "notes": "идемпотентно; --dry-run для плана",
    },
    {
        "name": "compare",
        "summary": "Сверка двух ящиков по папкам (Message-ID)",
        "read_only": True,
        "destructive": False,
    },
    {
        "name": "cleanup plan",
        "summary": "План чистки (CSV)",
        "read_only": True,
        "destructive": False,
    },
    {
        "name": "cleanup apply",
        "summary": "Удаление по плану",
        "destructive": True,
        "requires": "--confirm DELETE",
        "guardrails": ["--max-delete", "--no-expunge"],
    },
]

EXIT_CODES: dict[str, str] = {
    "0": "ok",
    "1": "error",
    "3": "connection",
    "4": "auth",
    "5": "confirmation required",
    "6": "config/credentials",
    "7": "not found / uidvalidity",
}


def describe() -> dict[str, Any]:
    """Машинный реестр возможностей imap-kit (для агентов и GUI)."""
    return {
        "tool": "imap-kit",
        "version": __version__,
        "operations": OPERATIONS,
        "credentials": "env/keyring/stdin/getpass; никогда не через argv",
        "exit_codes": EXIT_CODES,
    }
