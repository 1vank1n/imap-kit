"""Общие помощники CLI: коды выхода, коннект, вывод, прогресс.

Контракт для агентов: данные идут в stdout (в т.ч. JSON при --json), а прогресс и
ошибки — в stderr. Пароль никогда не принимается как аргумент командной строки.
"""

from __future__ import annotations

import json as jsonlib
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer

from imap_kit.backends.imap import ImapBackend
from imap_kit.config import Account, check_permissions, load_config, resolve_account
from imap_kit.credentials import resolve_password
from imap_kit.errors import (
    AuthenticationError,
    BackendConnectionError,
    ConfigError,
    ConfirmationRequired,
    CredentialsError,
    FolderError,
    ImapKitError,
    UidValidityChanged,
)
from imap_kit.progress import Progress, ProgressHook, null_progress
from imap_kit.utils import fmt_duration, human_size

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONNECTION = 3
EXIT_AUTH = 4
EXIT_CONFIRMATION = 5
EXIT_CONFIG = 6
EXIT_NOT_FOUND = 7


@dataclass
class State:
    json: bool = False


def get_state(ctx: typer.Context) -> State:
    found = ctx.find_object(State)
    return found or State()


def err(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def emit_json(obj: Any) -> None:
    print(jsonlib.dumps(obj, ensure_ascii=False, indent=2))


def die(exc: ImapKitError) -> typer.Exit:
    """ImapKit-ошибку -> сообщение в stderr + подходящий код выхода."""
    code = EXIT_ERROR
    if isinstance(exc, AuthenticationError):
        code = EXIT_AUTH
    elif isinstance(exc, BackendConnectionError):
        code = EXIT_CONNECTION
    elif isinstance(exc, ConfirmationRequired):
        code = EXIT_CONFIRMATION
    elif isinstance(exc, ConfigError | CredentialsError):
        code = EXIT_CONFIG
    elif isinstance(exc, FolderError | UidValidityChanged):
        code = EXIT_NOT_FOUND
    err(f"Ошибка: {exc}")
    return typer.Exit(code)


def build_account(
    *,
    account: str | None,
    config_path: str | None,
    host: str | None,
    user: str | None,
    port: int | None,
    no_ssl: bool,
) -> Account:
    """Собрать Account: inline host+user или запись из конфига (с оверрайдами)."""
    if host and user:
        return Account(host=host, user=user, port=port or 993, ssl=not no_ssl)
    if host or user:
        raise ConfigError(
            "Для inline-подключения нужны и --host, и --user (или используйте --account)"
        )

    path = Path(config_path) if config_path else None
    config = load_config(path)
    for warning in check_permissions(path or Path("~")):  # предупреждение о правах
        err(warning)
    resolved = resolve_account(config, account)
    if port:
        resolved.port = port
    if no_ssl:
        resolved.ssl = False
    return resolved


def connect_account(
    account: Account,
    *,
    env_var: str | None,
    read_stdin: bool,
) -> ImapBackend:
    password = resolve_password(
        inline=account.password,
        env_var=env_var or account.password_env,
        command=account.password_command,
        use_keyring=account.keyring,
        keyring_service=account.host,
        keyring_user=account.user,
        read_stdin=read_stdin,
        prompt=f"IMAP пароль [{account.user}@{account.host}]: ",
    )
    return ImapBackend.connect(
        host=account.host,
        user=account.user,
        password=password,
        port=account.port,
        ssl=account.ssl,
    )


def stderr_progress(enabled: bool = True) -> ProgressHook:
    """Хук прогресса, печатающий в stderr (stdout остаётся чистым для данных)."""
    if not enabled:
        return null_progress
    started = time.time()

    def hook(event: Progress) -> None:
        elapsed = fmt_duration(time.time() - started)
        if event.kind == "folder-start":
            err(f"[{elapsed}] папка «{event.folder}»: {event.total} писем")
        elif event.kind == "folder-done":
            size = human_size(event.seen_bytes)
            err(f"[{elapsed}] «{event.folder}»: {event.current} писем, {size}")
        elif event.kind == "message":
            err(
                f"[{elapsed}] «{event.folder}» {event.current}/{event.total} "
                f"(скопировано {event.copied}, дубли {event.skipped}, ошибки {event.failed})"
            )
        elif event.kind == "info" and event.message:
            err(f"[{elapsed}] {event.message}: {event.current}")

    return hook
