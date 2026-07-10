"""imap-kit — перенос, аудит, чистка и оценка размера IMAP-ящиков.

Библиотечное ядро (``imap_kit.operations``, ``imap_kit.backends``, модели) не
тянет сторонних зависимостей; Typer/rich нужны только CLI (``imap_kit.cli``).
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from imap_kit.backends.imap import ImapBackend

try:
    __version__ = version("imap-kit")
except PackageNotFoundError:  # запуск из дерева исходников без установки
    __version__ = "0.0.0+dev"

__all__ = ["ImapBackend", "__version__"]
