# Использование

Все команды принимают либо `--account NAME` (из конфига), либо inline-подключение
`--host/--user` (пароль — не аргументом, см. [Безопасность](security.md)).
Флаг `--json` даёт машинный вывод в stdout (прогресс идёт в stderr).

## Конфиг

```bash
imap-kit config init          # записать пример в ~/.config/imap-kit/config.toml
imap-kit config show          # показать аккаунты (без секретов)
```

```toml
default_account = "personal"

[accounts.personal]
host = "imap.example.com"
user = "me@example.com"
password_env = "IMAP_KIT_PERSONAL_PW"
```

## size — размер ящика

```bash
imap-kit size --account personal
imap-kit --json size --account personal
```

## audit — аудит папки (read-only)

```bash
imap-kit audit --account personal --folder Archive --out audit --top 30
```

Создаёт `senders.csv`, `domains.csv`, `lists.csv`, `subjects.csv`,
`bulk_candidates.csv`. Ничего не удаляет.

## backup — экспорт писем

```bash
imap-kit backup --account personal --folder Sent --out backup_sent
imap-kit backup --account personal --out backup_full   # все папки
```

Пишет `<папка>/<uid>.eml` + `<папка>/index.jsonl` (uid, uidvalidity, message-id,
дата, флаги). Инкрементально: повторный запуск дописывает только новое. Удобно
как страховка перед `cleanup`.

## import — загрузка бэкапа обратно

```bash
imap-kit import --account personal --from backup_sent/Sent --folder Sent
```

Читает `<uid>.eml` + `index.jsonl`, восстанавливает флаги и дату, пропускает уже
существующие письма (по `Message-ID`).

## compare — сверка двух ящиков

```bash
imap-kit compare --src-account old --dst-account new
```

По каждой папке показывает число писем на A и B и сколько уникально на каждой
стороне (проверка полноты переноса).

## migrate — перенос ящика

```bash
imap-kit migrate \
  --src-account old --dst-account new \
  --after 2024-01-31 --map "Sent=Отправленные" --dry-run
```

Идемпотентно: дубли (по `Message-ID`) пропускаются, флаги и дата письма
сохраняются. Уберите `--dry-run` для реального переноса.

## cleanup — двухфазная чистка

```bash
# 1. план (ничего не удаляет)
imap-kit cleanup plan --account personal --folder Sent \
  --with-attachments --older-than-years 2 \
  --exclude-file keep.txt --exclude-scope to --out plan.csv

# 2. применение — только с явным подтверждением
imap-kit cleanup apply --account personal --plan plan.csv \
  --confirm DELETE --max-delete 5000
```

Guardrails: план сверяет UIDVALIDITY при применении, `--max-delete` ограничивает
объём, `--no-expunge` только помечает `\Deleted` без окончательного удаления.

## Коды выхода

`0` ok · `1` ошибка · `3` соединение · `4` авторизация · `5` нужно подтверждение
· `6` конфиг/креды · `7` не найдено / UIDVALIDITY. Полный реестр операций для
агентов: `imap-kit describe`.
