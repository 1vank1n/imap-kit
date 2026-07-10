"""Локальный web-GUI imap-kit (сайдкар). Зависимости — в extra `gui`."""

from __future__ import annotations

from imap_kit.web.app import create_app

__all__ = ["create_app"]
