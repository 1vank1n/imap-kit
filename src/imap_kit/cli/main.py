"""CLI imap-kit (Typer). Единый инструмент поверх операций библиотеки."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from imap_kit import __version__
from imap_kit.cli.common import (
    EXIT_ERROR,
    State,
    build_account,
    connect_account,
    die,
    emit_json,
    err,
    get_state,
    stderr_progress,
)
from imap_kit.config import config_path, load_config, write_example_config
from imap_kit.errors import ImapKitError
from imap_kit.operations import (
    DEFAULT_SKIP,
    apply_cleanup,
    audit,
    backup,
    compare,
    import_messages,
    measure_size,
    migrate,
    plan_cleanup,
    read_plan_csv,
    write_plan_csv,
)
from imap_kit.registry import describe as registry_describe
from imap_kit.utils import cutoff_by_years, human_size, parse_user_date

app = typer.Typer(
    help="imap-kit — перенос, аудит, чистка и размер IMAP-ящиков.",
    no_args_is_help=True,
    add_completion=False,
)

# --- переиспользуемые опции подключения (один endpoint) ---
AccountOpt = Annotated[str | None, typer.Option("--account", "-a", help="Аккаунт из конфига")]
HostOpt = Annotated[str | None, typer.Option("--host", help="IMAP-хост (inline вместо --account)")]
UserOpt = Annotated[str | None, typer.Option("--user", help="Логин")]
PortOpt = Annotated[int | None, typer.Option("--port", help="Порт (по умолчанию 993)")]
NoSslOpt = Annotated[bool, typer.Option("--no-ssl", help="Без SSL")]
ConfigOpt = Annotated[str | None, typer.Option("--config", help="Путь к config.toml")]
PwEnvOpt = Annotated[str | None, typer.Option("--password-env", help="Env-переменная с паролем")]
PwStdinOpt = Annotated[bool, typer.Option("--password-stdin", help="Пароль из stdin")]


def _version_callback(value: bool) -> None:
    if value:
        print(__version__)
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    json_out: Annotated[bool, typer.Option("--json", help="Машинный вывод JSON в stdout")] = False,
    _version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Версия"),
    ] = False,
) -> None:
    ctx.obj = State(json=json_out)


@app.command()
def size(
    ctx: typer.Context,
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Размер ящика по папкам."""
    state = get_state(ctx)
    try:
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc

    try:
        report = measure_size(backend, on_progress=stderr_progress())
    finally:
        backend.close()

    if state.json:
        emit_json(
            {
                "folders": [
                    {
                        "folder": f.folder,
                        "messages": f.messages,
                        "size_bytes": f.size_bytes,
                        "size_human": f.size_human,
                    }
                    for f in report.folders
                ],
                "total_messages": report.total_messages,
                "total_bytes": report.total_bytes,
                "total_human": report.total_human,
            }
        )
        return
    for folder in report.folders:
        print(f"{folder.folder:40.40} {folder.messages:6d}  {folder.size_human}")
    print("-" * 64)
    print(f"ИТОГО: {report.total_messages} писем, {report.total_human}")


def audit_cmd(
    ctx: typer.Context,
    folder: Annotated[str, typer.Option("--folder", help="Папка для анализа")] = "Archive",
    out: Annotated[Path, typer.Option("--out", help="Каталог для CSV-отчётов")] = Path("audit"),
    top: Annotated[int, typer.Option("--top", help="Сколько кандидатов показать")] = 30,
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Read-only CSV-аудит папки (ничего не удаляет)."""
    state = get_state(ctx)
    try:
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc

    try:
        report = audit(backend, folder, out, top=top, on_progress=stderr_progress())
    finally:
        backend.close()

    if state.json:
        emit_json(
            {
                "folder": report.folder,
                "message_count": report.message_count,
                "total_size": report.total_size,
                "total_human": report.total_human,
                "out_dir": report.out_dir,
                "top_bulk": [
                    {
                        "sender": b.sender,
                        "count": b.count,
                        "size_bytes": b.size_bytes,
                        "size_human": b.size_human,
                        "reasons": b.reasons,
                    }
                    for b in report.top_bulk
                ],
            }
        )
        return
    print(f"Папка: {report.folder}")
    print(f"Писем: {report.message_count}, размер: {report.total_human}")
    print(f"Отчёты: {report.out_dir}")
    print("Крупнейшие кандидаты на чистку:")
    for b in report.top_bulk:
        print(f"{b.size_human:>10}  {b.count:>6}  {b.sender}  [{b.reasons}]")


app.command("audit")(audit_cmd)


@app.command()
def backup_cmd(
    ctx: typer.Context,
    out: Annotated[Path, typer.Option("--out", help="Каталог для бэкапа")],
    folder: Annotated[
        str | None, typer.Option("--folder", help="Одна папка (по умолчанию все)")
    ] = None,
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Экспорт папок в .eml + JSONL-сайдкар (инкрементально, бэкап перед чисткой)."""
    state = get_state(ctx)
    try:
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc

    try:
        result = backup(backend, out, folder=folder, on_progress=stderr_progress())
    finally:
        backend.close()

    if state.json:
        emit_json(
            {
                "path": result.path,
                "total_exported": result.total_exported,
                "total_skipped": result.total_skipped,
                "folders": [
                    {"folder": f.folder, "exported": f.exported, "skipped": f.skipped}
                    for f in result.folders
                ],
            }
        )
        return
    for f in result.folders:
        print(f"«{f.folder}»: выгружено {f.exported}, пропущено {f.skipped}")
    print(f"Бэкап: {result.path} (всего выгружено {result.total_exported})")


app.command("backup")(backup_cmd)


def import_cmd(
    ctx: typer.Context,
    source: Annotated[Path, typer.Option("--from", help="Каталог бэкапа (.eml + index.jsonl)")],
    folder: Annotated[str, typer.Option("--folder", help="Целевая папка ящика")],
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Загрузить бэкап (.eml + сайдкар) в папку ящика (дедуп по Message-ID)."""
    state = get_state(ctx)
    try:
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc

    try:
        result = import_messages(backend, source, folder=folder, on_progress=stderr_progress())
    except ImapKitError as exc:
        backend.close()
        raise die(exc) from exc
    finally:
        backend.close()

    if state.json:
        emit_json(
            {
                "folder": result.folder,
                "imported": result.imported,
                "skipped": result.skipped,
                "failed": result.failed,
            }
        )
        return
    print(
        f"«{result.folder}»: загружено {result.imported}, "
        f"дубли {result.skipped}, ошибки {result.failed}"
    )


app.command("import")(import_cmd)


def migrate_cmd(
    ctx: typer.Context,
    src_account: Annotated[
        str | None, typer.Option("--src-account", help="Источник (конфиг)")
    ] = None,
    src_host: Annotated[str | None, typer.Option("--src-host")] = None,
    src_user: Annotated[str | None, typer.Option("--src-user")] = None,
    src_port: Annotated[int | None, typer.Option("--src-port")] = None,
    src_no_ssl: Annotated[bool, typer.Option("--src-no-ssl")] = False,
    dst_account: Annotated[
        str | None, typer.Option("--dst-account", help="Приёмник (конфиг)")
    ] = None,
    dst_host: Annotated[str | None, typer.Option("--dst-host")] = None,
    dst_user: Annotated[str | None, typer.Option("--dst-user")] = None,
    dst_port: Annotated[int | None, typer.Option("--dst-port")] = None,
    dst_no_ssl: Annotated[bool, typer.Option("--dst-no-ssl")] = False,
    config: ConfigOpt = None,
    only: Annotated[list[str] | None, typer.Option("--only", help="Только эти папки")] = None,
    skip: Annotated[list[str] | None, typer.Option("--skip", help="Пропустить папки")] = None,
    folder_map: Annotated[
        list[str] | None, typer.Option("--map", help="Переименование SRC=DST")
    ] = None,
    after: Annotated[str | None, typer.Option("--after", help="Только письма новее даты")] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Только план, без копирования")
    ] = False,
    src_password_env: Annotated[str | None, typer.Option("--src-password-env")] = None,
    dst_password_env: Annotated[str | None, typer.Option("--dst-password-env")] = None,
) -> None:
    """Перенос папок между двумя ящиками (идемпотентно, дедуп по Message-ID)."""
    state = get_state(ctx)
    try:
        src_cfg = build_account(
            account=src_account,
            config_path=config,
            host=src_host,
            user=src_user,
            port=src_port,
            no_ssl=src_no_ssl,
        )
        dst_cfg = build_account(
            account=dst_account,
            config_path=config,
            host=dst_host,
            user=dst_user,
            port=dst_port,
            no_ssl=dst_no_ssl,
        )
        after_date = parse_user_date(after) if after else None
        mapping = _parse_folder_map(folder_map)
        src_backend = connect_account(
            src_cfg, env_var=src_password_env or "IMAP_KIT_SRC_PASSWORD", read_stdin=False
        )
    except ImapKitError as exc:
        raise die(exc) from exc
    except ValueError as exc:
        err(f"Ошибка: {exc}")
        raise typer.Exit(EXIT_ERROR) from exc

    try:
        dst_backend = connect_account(
            dst_cfg, env_var=dst_password_env or "IMAP_KIT_DST_PASSWORD", read_stdin=False
        )
    except ImapKitError as exc:
        src_backend.close()
        raise die(exc) from exc

    try:
        result = migrate(
            src_backend,
            dst_backend,
            only=only or None,
            skip=tuple(skip) if skip else DEFAULT_SKIP,
            folder_map=mapping,
            after=after_date,
            dry_run=dry_run,
            on_progress=stderr_progress(),
        )
    finally:
        src_backend.close()
        dst_backend.close()

    if state.json:
        emit_json(
            {
                "dry_run": result.dry_run,
                "folders": [
                    {
                        "source": f.source,
                        "target": f.target,
                        "total": f.total,
                        "copied": f.copied,
                        "skipped": f.skipped,
                        "failed": f.failed,
                    }
                    for f in result.folders
                ],
                "total_copied": result.total_copied,
                "total_skipped": result.total_skipped,
                "total_failed": result.total_failed,
            }
        )
        return
    for f in result.folders:
        print(
            f"«{f.source}» -> «{f.target}»: {f.total} писем "
            f"(copied {f.copied}, dup {f.skipped}, err {f.failed})"
        )
    prefix = "DRY-RUN: " if result.dry_run else ""
    print(
        f"{prefix}Итого: скопировано {result.total_copied}, "
        f"дубли {result.total_skipped}, ошибки {result.total_failed}"
    )


app.command("migrate")(migrate_cmd)


def compare_cmd(
    ctx: typer.Context,
    src_account: Annotated[
        str | None, typer.Option("--src-account", help="Ящик A (конфиг)")
    ] = None,
    src_host: Annotated[str | None, typer.Option("--src-host")] = None,
    src_user: Annotated[str | None, typer.Option("--src-user")] = None,
    src_port: Annotated[int | None, typer.Option("--src-port")] = None,
    src_no_ssl: Annotated[bool, typer.Option("--src-no-ssl")] = False,
    dst_account: Annotated[
        str | None, typer.Option("--dst-account", help="Ящик B (конфиг)")
    ] = None,
    dst_host: Annotated[str | None, typer.Option("--dst-host")] = None,
    dst_user: Annotated[str | None, typer.Option("--dst-user")] = None,
    dst_port: Annotated[int | None, typer.Option("--dst-port")] = None,
    dst_no_ssl: Annotated[bool, typer.Option("--dst-no-ssl")] = False,
    config: ConfigOpt = None,
    src_password_env: Annotated[str | None, typer.Option("--src-password-env")] = None,
    dst_password_env: Annotated[str | None, typer.Option("--dst-password-env")] = None,
) -> None:
    """Сверить два ящика по папкам (Message-ID): что есть только на A / только на B."""
    state = get_state(ctx)
    try:
        src_cfg = build_account(
            account=src_account,
            config_path=config,
            host=src_host,
            user=src_user,
            port=src_port,
            no_ssl=src_no_ssl,
        )
        dst_cfg = build_account(
            account=dst_account,
            config_path=config,
            host=dst_host,
            user=dst_user,
            port=dst_port,
            no_ssl=dst_no_ssl,
        )
        src_backend = connect_account(
            src_cfg, env_var=src_password_env or "IMAP_KIT_SRC_PASSWORD", read_stdin=False
        )
    except ImapKitError as exc:
        raise die(exc) from exc

    try:
        dst_backend = connect_account(
            dst_cfg, env_var=dst_password_env or "IMAP_KIT_DST_PASSWORD", read_stdin=False
        )
    except ImapKitError as exc:
        src_backend.close()
        raise die(exc) from exc

    try:
        result = compare(src_backend, dst_backend, on_progress=stderr_progress())
    finally:
        src_backend.close()
        dst_backend.close()

    if state.json:
        emit_json(
            {
                "in_sync": result.in_sync,
                "folders": [
                    {
                        "folder": f.folder,
                        "count_a": f.count_a,
                        "count_b": f.count_b,
                        "only_a": f.only_a,
                        "only_b": f.only_b,
                    }
                    for f in result.folders
                ],
            }
        )
        return
    print(f"{'Папка':30.30} {'A':>7} {'B':>7} {'только A':>9} {'только B':>9}")
    for f in result.folders:
        print(f"{f.folder:30.30} {f.count_a:7d} {f.count_b:7d} {f.only_a:9d} {f.only_b:9d}")
    print("Ящики синхронны." if result.in_sync else "Есть расхождения (см. столбцы «только»).")


app.command("compare")(compare_cmd)


cleanup_app = typer.Typer(help="Двухфазная чистка папки: plan -> apply.", no_args_is_help=True)
app.add_typer(cleanup_app, name="cleanup")


@cleanup_app.command("plan")
def cleanup_plan_cmd(
    ctx: typer.Context,
    folder: Annotated[str, typer.Option("--folder", help="Папка для чистки")],
    out: Annotated[Path, typer.Option("--out", help="Файл CSV-плана")] = Path("cleanup_plan.csv"),
    with_attachments: Annotated[
        bool, typer.Option("--with-attachments", help="Только со вложениями")
    ] = False,
    older_than_years: Annotated[int | None, typer.Option("--older-than-years")] = None,
    older_than_date: Annotated[
        str | None, typer.Option("--older-than-date", help="YYYY-MM-DD")
    ] = None,
    min_size_mb: Annotated[
        float, typer.Option("--min-size-mb", help="Минимальный размер письма, MB")
    ] = 0,
    exclude_email: Annotated[list[str] | None, typer.Option("--exclude-email")] = None,
    exclude_file: Annotated[list[str] | None, typer.Option("--exclude-file")] = None,
    exclude_scope: Annotated[
        str, typer.Option("--exclude-scope", help="participants|recipients|to|sender")
    ] = "participants",
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Построить план чистки (CSV). Ничего не удаляет."""
    state = get_state(ctx)
    try:
        older_than = _resolve_cutoff(older_than_years, older_than_date)
        excludes = _load_excludes(exclude_email, exclude_file)
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc
    except ValueError as exc:
        err(f"Ошибка: {exc}")
        raise typer.Exit(EXIT_ERROR) from exc

    try:
        plan = plan_cleanup(
            backend,
            folder,
            with_attachments=with_attachments,
            older_than=older_than,
            min_size_mb=min_size_mb,
            exclude_emails=excludes,
            exclude_scope=exclude_scope,
            on_progress=stderr_progress(),
        )
    except ValueError as exc:
        backend.close()
        err(f"Ошибка: {exc}")
        raise typer.Exit(EXIT_ERROR) from exc
    finally:
        backend.close()

    write_plan_csv(plan, out)
    if state.json:
        emit_json(
            {
                "folder": plan.folder,
                "uidvalidity": plan.uidvalidity,
                "scanned": plan.scanned,
                "candidates": len(plan.candidates),
                "total_size": plan.total_size,
                "excluded_count": plan.excluded_count,
                "plan_file": str(out),
            }
        )
        return
    print(f"Папка: {plan.folder}")
    print(f"Просканировано: {plan.scanned}")
    print(f"Кандидатов: {len(plan.candidates)} ({_human(plan.total_size)})")
    print(f"Исключено: {plan.excluded_count}")
    print(f"CSV-план: {out}")
    print(
        "Dry-run: ничего не удалено. Для удаления: "
        f"imap-kit cleanup apply --plan {out} --confirm DELETE"
    )


@cleanup_app.command("apply")
def cleanup_apply_cmd(
    ctx: typer.Context,
    plan_file: Annotated[Path, typer.Option("--plan", help="CSV-план из `cleanup plan`")],
    confirm: Annotated[str, typer.Option("--confirm", help="Введите DELETE, чтобы удалить")] = "",
    no_expunge: Annotated[
        bool, typer.Option("--no-expunge", help="Только пометить \\Deleted")
    ] = False,
    max_delete: Annotated[
        int | None, typer.Option("--max-delete", help="Отказ, если кандидатов больше")
    ] = None,
    account: AccountOpt = None,
    host: HostOpt = None,
    user: UserOpt = None,
    port: PortOpt = None,
    no_ssl: NoSslOpt = False,
    config: ConfigOpt = None,
    password_env: PwEnvOpt = None,
    password_stdin: PwStdinOpt = False,
) -> None:
    """Применить план чистки. Требует --confirm DELETE."""
    state = get_state(ctx)
    try:
        plan = read_plan_csv(plan_file)
        account_cfg = build_account(
            account=account, config_path=config, host=host, user=user, port=port, no_ssl=no_ssl
        )
        backend = connect_account(account_cfg, env_var=password_env, read_stdin=password_stdin)
    except ImapKitError as exc:
        raise die(exc) from exc
    except ValueError as exc:
        err(f"Ошибка: {exc}")
        raise typer.Exit(EXIT_ERROR) from exc

    try:
        result = apply_cleanup(
            backend,
            plan,
            confirm=confirm == "DELETE",
            expunge=not no_expunge,
            max_delete=max_delete,
            on_progress=stderr_progress(),
        )
    except ImapKitError as exc:
        backend.close()
        raise die(exc) from exc
    finally:
        backend.close()

    if state.json:
        emit_json({"folder": result.folder, "marked": result.marked, "expunged": result.expunged})
        return
    print(f"Папка «{result.folder}»: помечено {result.marked}, удалено {result.expunged}")


config_app = typer.Typer(help="Конфиг: init / path / show.", no_args_is_help=True)
app.add_typer(config_app, name="config")


@config_app.command("init")
def config_init(
    path: Annotated[Path | None, typer.Option("--path", help="Куда записать пример")] = None,
) -> None:
    """Записать пример конфига."""
    target = write_example_config(path)
    err(f"Записан пример конфига: {target} (заполните и сделайте chmod 600)")
    print(target)


@config_app.command("path")
def config_path_cmd() -> None:
    """Показать путь к конфигу по умолчанию."""
    print(config_path())


@config_app.command("show")
def config_show(
    path: Annotated[Path | None, typer.Option("--config", help="Путь к config.toml")] = None,
) -> None:
    """Показать аккаунты из конфига (без секретов)."""
    try:
        cfg = load_config(path)
    except ImapKitError as exc:
        raise die(exc) from exc
    if not cfg.accounts:
        err("Аккаунтов нет. Создайте конфиг: imap-kit config init")
        return
    for name, acc in cfg.accounts.items():
        marker = " (default)" if name == cfg.default_account else ""
        print(f"{name}{marker}: {acc.user}@{acc.host}:{acc.port} ssl={acc.ssl}")


@app.command()
def describe() -> None:
    """Машинный реестр операций (JSON) — для агентов."""
    emit_json(registry_describe())


@app.command()
def serve(
    host: Annotated[
        str, typer.Option("--host", help="Адрес (по умолчанию loopback)")
    ] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Порт")] = 8765,
    token: Annotated[
        str | None, typer.Option("--token", help="Токен доступа (иначе сгенерируется)")
    ] = None,
) -> None:
    """Запустить локальный web-GUI (сайдкар). Нужен extra: pip install imap-kit[gui]."""
    import secrets

    try:
        import uvicorn

        from imap_kit.web import create_app
    except ImportError as exc:
        err(f"Ошибка: web-GUI требует зависимостей. Установите: pip install imap-kit[gui] ({exc})")
        raise typer.Exit(EXIT_ERROR) from exc

    access_token = token or secrets.token_urlsafe(16)
    err(f"imap-kit GUI: http://{host}:{port}/?token={access_token}")
    err("Только для локального использования (loopback). Ctrl+C для остановки.")
    uvicorn.run(create_app(access_token), host=host, port=port, log_level="warning")


def _parse_folder_map(pairs: list[str] | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for item in pairs or []:
        if "=" not in item:
            raise ValueError(f"--map ожидает SRC=DST, получено {item!r}")
        source, target = item.split("=", 1)
        mapping[source.strip()] = target.strip()
    return mapping


def _resolve_cutoff(years: int | None, iso_date: str | None) -> date | None:
    if iso_date:
        return date.fromisoformat(iso_date)
    if years is not None:
        return cutoff_by_years(years)
    return None


def _load_excludes(emails: list[str] | None, files: list[str] | None) -> set[str]:
    result: set[str] = set()
    for value in emails or []:
        result.update(_split_emails(value))
    for file_path in files or []:
        for line in Path(file_path).read_text(encoding="utf-8").splitlines():
            cleaned = line.split("#", 1)[0].strip()
            if cleaned:
                result.update(_split_emails(cleaned))
    return result


def _split_emails(value: str) -> set[str]:

    return {part.strip().lower() for part in re.split(r"[\s,;]+", value) if part.strip()}


def _human(size: int) -> str:

    return human_size(size)


if __name__ == "__main__":
    app()
