"""Тесты конфигурации и резолвинга пароля."""

from __future__ import annotations

from pathlib import Path

import pytest

from imap_kit.config import load_config, resolve_account
from imap_kit.credentials import resolve_password
from imap_kit.errors import ConfigError, CredentialsError

_TOML = """
default_account = "a"

[accounts.a]
host = "imap.a.com"
user = "me@a.com"
password_env = "PW_A"

[accounts.b]
host = "imap.b.com"
user = "me@b.com"
"""


def test_load_and_resolve_account(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(_TOML, encoding="utf-8")
    cfg = load_config(path)
    assert set(cfg.accounts) == {"a", "b"}
    assert resolve_account(cfg).host == "imap.a.com"
    assert resolve_account(cfg, "b").host == "imap.b.com"
    with pytest.raises(ConfigError):
        resolve_account(cfg, "missing")


def test_missing_config_is_empty(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.accounts == {}
    assert cfg.default_account is None


def test_bad_toml_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text("[accounts.a]\nhost = \n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_password_named_and_generic_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PW_NAMED", "named")
    monkeypatch.setenv("IMAP_KIT_PASSWORD", "generic")
    assert resolve_password(env_var="PW_NAMED") == "named"
    monkeypatch.delenv("PW_NAMED")
    assert resolve_password() == "generic"


def test_password_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IMAP_KIT_PASSWORD", raising=False)
    assert resolve_password(command="printf secret") == "secret"


def test_password_missing_noninteractive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IMAP_KIT_PASSWORD", raising=False)
    with pytest.raises(CredentialsError):
        resolve_password(interactive=False)
