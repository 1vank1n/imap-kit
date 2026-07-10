"""Почтовые бэкенды imap-kit."""

from __future__ import annotations

from imap_kit.backends.base import (
    BackendCapabilities,
    FolderSession,
    MailboxBackend,
)
from imap_kit.backends.imap import ImapBackend

__all__ = [
    "BackendCapabilities",
    "FolderSession",
    "ImapBackend",
    "MailboxBackend",
]
