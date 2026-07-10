"""Позволяет запускать CLI как `python -m imap_kit`."""

from __future__ import annotations

from imap_kit.cli.main import app

if __name__ == "__main__":
    app()
