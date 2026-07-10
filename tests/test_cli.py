"""Smoke-тесты CLI: version, describe (реестр для агентов), config."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from imap_kit.cli.main import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0.dev0"


def test_describe_is_machine_readable() -> None:
    result = runner.invoke(app, ["describe"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["tool"] == "imap-kit"
    names = {op["name"] for op in data["operations"]}
    assert {"size", "audit", "migrate", "cleanup plan", "cleanup apply"} <= names
    apply_op = next(op for op in data["operations"] if op["name"] == "cleanup apply")
    assert apply_op["destructive"] is True


def test_config_path() -> None:
    result = runner.invoke(app, ["config", "path"])
    assert result.exit_code == 0
    assert "imap-kit" in result.stdout


def test_no_args_shows_help() -> None:
    result = runner.invoke(app, [])
    assert "Usage" in result.output
