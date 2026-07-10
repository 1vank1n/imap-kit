"""Конфигурация: аккаунты в TOML по XDG-пути, с профилями.

Секреты в конфиге не приветствуются: у файла с паролем должны быть права 0600
(предупреждаем, если нет). Предпочтительно указывать ``password_env`` /
``password_command`` / ``keyring`` — см. :mod:`imap_kit.credentials`.
"""

from __future__ import annotations

import contextlib
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from imap_kit.errors import ConfigError

APP_NAME = "imap-kit"
ENV_CONFIG = "IMAP_KIT_CONFIG"


@dataclass
class Account:
    """Реквизиты одного ящика. Пароль резолвится отдельно (см. credentials)."""

    host: str
    user: str
    port: int = 993
    ssl: bool = True
    password: str | None = None
    password_env: str | None = None
    password_command: str | None = None
    keyring: bool = False


@dataclass
class Config:
    accounts: dict[str, Account] = field(default_factory=dict)
    default_account: str | None = None


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_NAME


def config_path() -> Path:
    override = os.environ.get(ENV_CONFIG)
    return Path(override) if override else config_dir() / "config.toml"


def load_config(path: Path | None = None) -> Config:
    target = path or config_path()
    if not target.exists():
        return Config()
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Не удалось прочитать конфиг {target}: {exc}") from exc
    return _parse_config(data, target)


def _parse_config(data: dict[str, Any], source: Path) -> Config:
    raw_accounts = data.get("accounts", {})
    if not isinstance(raw_accounts, dict):
        raise ConfigError(f"{source}: секция [accounts] должна быть таблицей")

    accounts: dict[str, Account] = {}
    for name, spec in raw_accounts.items():
        if not isinstance(spec, dict):
            raise ConfigError(f"{source}: аккаунт «{name}» должен быть таблицей")
        try:
            accounts[name] = Account(
                host=spec["host"],
                user=spec["user"],
                port=int(spec.get("port", 993)),
                ssl=bool(spec.get("ssl", True)),
                password=spec.get("password"),
                password_env=spec.get("password_env"),
                password_command=spec.get("password_command"),
                keyring=bool(spec.get("keyring", False)),
            )
        except KeyError as exc:
            raise ConfigError(f"{source}: аккаунт «{name}» без обязательного поля {exc}") from exc

    default = data.get("default_account")
    if default is not None and default not in accounts:
        raise ConfigError(f"{source}: default_account = «{default}» не найден среди аккаунтов")
    return Config(accounts=accounts, default_account=default)


def resolve_account(config: Config, name: str | None = None) -> Account:
    """Выбрать аккаунт по имени / default_account / единственному в конфиге."""
    chosen = name or config.default_account
    if chosen is None:
        if len(config.accounts) == 1:
            return next(iter(config.accounts.values()))
        raise ConfigError("Не указан аккаунт и не задан default_account")
    try:
        return config.accounts[chosen]
    except KeyError:
        raise ConfigError(f"Аккаунт «{chosen}» не найден в конфиге") from None


def check_permissions(path: Path) -> list[str]:
    """Предупреждения о слишком открытых правах файла конфига (POSIX)."""
    try:
        mode = path.stat().st_mode
    except OSError:
        return []
    if os.name == "posix" and mode & 0o077:
        return [
            f"У {path} права {oct(mode & 0o777)} — файл доступен другим. "
            f"Рекомендуется: chmod 600 {path}"
        ]
    return []


EXAMPLE_CONFIG = """\
# Конфиг imap-kit. Держите файл с правами 0600.
# Пароли лучше не хранить здесь: используйте password_env / password_command / keyring.

default_account = "personal"

[accounts.personal]
host = "imap.example.com"
user = "me@example.com"
port = 993
# Пароль из переменной окружения (рекомендуется):
password_env = "IMAP_KIT_PERSONAL_PW"

[accounts.work]
host = "outlook.office365.com"
user = "me@work.com"
# Пароль из системного keychain (нужен extra: pip install imap-kit[keyring]):
keyring = true

[accounts.legacy]
host = "mail.old.example"
user = "me@old.example"
# Пароль из внешней команды (напр. менеджер паролей):
password_command = "pass show mail/old"
"""


def write_example_config(path: Path | None = None) -> Path:
    """Записать пример конфига (для `imap-kit config init`)."""
    target = path or config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(EXAMPLE_CONFIG, encoding="utf-8")
    with contextlib.suppress(OSError):
        target.chmod(0o600)
    return target
