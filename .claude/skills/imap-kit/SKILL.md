---
name: imap-kit
description: Выполнять операции с IMAP-ящиками через CLI imap-kit — перенос почты между ящиками, аудит папки, бэкап писем в .eml, безопасная чистка старых писем/вложений, размер ящика. Триггерься, когда пользователь просит перенести/скопировать/смигрировать почту, почистить папку (Sent/Archive) от старых писем или вложений, оценить размер ящика, сделать бэкап писем, или даёт IMAP-реквизиты (host/user/пароль). Также по словам «imap», «перенос почты», «migrate mailbox», «почистить ящик».
---

# imap-kit — работа с IMAP-ящиками из CLI

imap-kit — инструмент для переноса, аудита, бэкапа, чистки и оценки размера
IMAP-ящиков. Выполняй операции через его CLI; **не пиши собственные imaplib-скрипты**.

## Как запускать

- Установлен как пакет: `imap-kit ...`
- Из исходников репозитория: `uv run imap-kit ...`
- Реестр операций в JSON (для ориентировки): `imap-kit describe`
- Справка по любой команде: `imap-kit <команда> --help`

Глобальный флаг `--json` даёт машинный вывод в stdout (прогресс — в stderr).
Ставь его сразу после `imap-kit`: `imap-kit --json size ...`.

## КРИТИЧНО: учётные данные

**Никогда не передавай пароль аргументом командной строки.** Способы (по
приоритету):

1. `--password-env ИМЯ` + положить пароль в эту env-переменную;
2. общая переменная `IMAP_KIT_PASSWORD` (для одного ящика);
3. для migrate — `IMAP_KIT_SRC_PASSWORD` и `IMAP_KIT_DST_PASSWORD`;
4. `--password-stdin` (передать пароль в stdin процесса);
5. keyring / `password_command` через конфиг-аккаунт (`--account`).

Если пароль не задан и терминал интерактивный — спросят через getpass. В
неинтерактивном режиме без секрета команда завершится кодом 6.

Подключение: либо `--account ИМЯ` (из `~/.config/imap-kit/config.toml`), либо
inline `--host ... --user ...`.

## Коды выхода

`0` ok · `1` ошибка · `3` соединение · `4` авторизация · `5` нужно подтверждение
(деструктив без `--confirm`) · `6` конфиг/креды · `7` не найдено / UIDVALIDITY.

## Операции

| Команда | Деструктив | Назначение |
|---------|-----------|-----------|
| `size` | нет | размер ящика по папкам |
| `audit --folder F --out DIR` | нет (read-only) | CSV-отчёты: отправители, домены, рассылки |
| `backup --out DIR [--folder F]` | нет | экспорт в .eml + сайдкар (инкрементально) |
| `migrate --src-* --dst-*` | нет (добавляет) | перенос папок между ящиками, идемпотентно |
| `cleanup plan ...` | нет | построить CSV-план удаления |
| `cleanup apply --plan P --confirm DELETE` | **ДА** | удалить письма из плана |

## Рецепты

### 1. Перенести ящик на новый сервер
```bash
export IMAP_KIT_SRC_PASSWORD=... IMAP_KIT_DST_PASSWORD=...
# сначала dry-run — показать план без копирования
imap-kit migrate --src-host old.example --src-user me@old \
  --dst-host new.example --dst-user me@new --dry-run
# затем реальный перенос (безопасно перезапускать — дубли пропускаются)
imap-kit migrate --src-host old.example --src-user me@old \
  --dst-host new.example --dst-user me@new
```

### 2. Аудит перед чисткой
```bash
export IMAP_KIT_PASSWORD=...
imap-kit audit --host imap.example --user me --folder Archive --out audit
# посмотри audit/bulk_candidates.csv и audit/senders.csv, выбери что чистить
```

### 3. Безопасная чистка Sent (со страховкой)
```bash
export IMAP_KIT_PASSWORD=...
# 3.1 бэкап на всякий случай
imap-kit backup --host imap.example --user me --folder Sent --out backup_sent
# 3.2 план: вложения старше 2 лет, кроме писем важным адресатам (только поле To)
imap-kit cleanup plan --host imap.example --user me --folder Sent \
  --with-attachments --older-than-years 2 \
  --exclude-file keep.txt --exclude-scope to --out sent_plan.csv
# 3.3 покажи пользователю sent_plan.csv и объём; удаляй только после подтверждения
imap-kit cleanup apply --host imap.example --user me \
  --plan sent_plan.csv --confirm DELETE --max-delete 5000
```

## Guardrails (соблюдай всегда)

- Для migrate — сначала `--dry-run`, покажи план, потом запускай реально.
- Перед `cleanup apply` — обязательно `cleanup plan`, покажи пользователю CSV и
  суммарный объём; **не удаляй без явного согласия человека**.
- `cleanup apply` без `--confirm DELETE` НИЧЕГО не удалит (код 5) — это нормально.
- Ставь `--max-delete N` как предохранитель. Предлагай `backup` перед чисткой.
- UIDVALIDITY сверяется автоматически: если план устарел, apply откажется (код 7)
  — перестрой план заново.
