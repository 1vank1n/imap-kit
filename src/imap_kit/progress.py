"""Лёгкий канал прогресса для длительных операций.

Операции принимают необязательный колбэк ``on_progress`` и вызывают его с
событиями ``Progress``. Ядро не знает про rich/терминал — рендерит CLI.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Progress:
    """Одно событие прогресса.

    kind — тип: "folder-start" | "folder-done" | "message" | "info".
    """

    kind: str
    message: str = ""
    folder: str = ""
    current: int = 0
    total: int = 0
    copied: int = 0
    skipped: int = 0
    failed: int = 0
    seen_bytes: int = 0


ProgressHook = Callable[[Progress], None]


def null_progress(_event: Progress) -> None:
    """Колбэк-заглушка по умолчанию."""
