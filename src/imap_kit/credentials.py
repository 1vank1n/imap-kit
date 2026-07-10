"""Получение пароля без хранения в коде и без передачи через argv.

Порядок поиска (первый непустой выигрывает): внешняя команда → keyring →
именованная env-переменная → общая env ``IMAP_KIT_PASSWORD`` → inline из конфига →
stdin → интерактивный ввод. Пароль **никогда** не берётся из аргументов CLI.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys

from imap_kit.errors import CredentialsError

GENERIC_ENV = "IMAP_KIT_PASSWORD"


def resolve_password(
    *,
    inline: str | None = None,
    env_var: str | None = None,
    command: str | None = None,
    use_keyring: bool = False,
    keyring_service: str | None = None,
    keyring_user: str | None = None,
    read_stdin: bool = False,
    interactive: bool = True,
    prompt: str = "IMAP password: ",
) -> str:
    candidate: str | None = None
    if command:
        candidate = _from_command(command)
    if not candidate and use_keyring:
        candidate = _from_keyring(keyring_service, keyring_user)
    if not candidate and env_var:
        candidate = os.environ.get(env_var)
    if not candidate:
        candidate = os.environ.get(GENERIC_ENV)
    if not candidate and inline:
        candidate = inline
    if not candidate and read_stdin:
        candidate = sys.stdin.readline().rstrip("\r\n") or None
    if candidate:
        return candidate
    if interactive and sys.stdin.isatty():
        return getpass.getpass(prompt)
    raise CredentialsError(
        "Не удалось получить пароль. Задайте env/keyring/password_command "
        "или разрешите интерактивный ввод (запуск в терминале)."
    )


def _from_command(command: str) -> str:
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise CredentialsError(
            f"password_command завершилась с кодом {exc.returncode}: {command!r}"
        ) from exc
    return result.stdout.rstrip("\r\n")


def _from_keyring(service: str | None, user: str | None) -> str:
    if not service or not user:
        raise CredentialsError("Для keyring нужны service (host) и user")
    try:
        import keyring
    except ImportError as exc:
        raise CredentialsError(
            "keyring не установлен. Установите: pip install imap-kit[keyring]"
        ) from exc
    secret = keyring.get_password(service, user)
    if not secret:
        raise CredentialsError(
            f"В keyring нет пароля для service={service!r}, user={user!r}. "
            f"Добавьте: keyring set {service} {user}"
        )
    return str(secret)
