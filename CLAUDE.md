# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Обзор

**imap-kit** — библиотека + CLI для работы с IMAP-ящиками (перенос, аудит, чистка,
размер). Выросла из прототипа из 4 скриптов (теперь в [`prototype/`](prototype/) —
только для справки, не трогать). Полное исследование продукта и стека — в
[`docs/research/`](docs/research/). Зафиксированные решения: Python **≥3.14**,
лицензия **MIT**, сборка **uv_build**, CLI на **Typer**.

## Команды разработки

```bash
uv sync                      # окружение (Python 3.14) + dev-зависимости
uv run imap-kit --help       # CLI из исходников
uv run pytest -q             # все тесты (быстрые, без сети)
uv run pytest tests/test_cleanup.py::test_apply_rolls_back_on_expunge_failure  # один тест
uv run ruff check .          # линт
uv run ruff format .         # формат
uv run mypy                  # типы (strict)
uv build                     # sdist + wheel в dist/
```

## Архитектура

Слои (зависимость строго вниз): **`cli` → `operations` → `backends`**.

- **Ядро без сторонних зависимостей.** Всё, кроме `imap_kit/cli/`, импортирует
  только stdlib. Typer/rich — в `cli/`, `keyring` — опциональный extra. Не тащить
  сторонние импорты в `operations`/`backends`/`models`/и т.д.
- **`backends/base.py`** — Protocol'ы `MailboxBackend` и `FolderSession` +
  `BackendCapabilities`. Абстракция в почтовых терминах (папка/письмо/флаги/
  internal_date), не в терминах IMAP-протокола — задел под Gmail API / POP3 /
  mbox. **`backends/imap.py`** (`ImapBackend`) — единственная реализация: весь
  IMAP-специфичный код (IMAP4_SSL, `_MAXLINE`, разбор LIST/FETCH, UID-операции).
  UTF-7 имён папок — единый модуль `backends/imap_utf7.py`.
- **`operations/`** — по файлу на операцию (`migrate`, `audit`, `cleanup`,
  `size`), работают через Protocol бэкенда. Возвращают dataclass-результаты,
  прогресс — через колбэк `on_progress` (`progress.Progress`).
- **`cli/main.py`** — Typer-приложение; `cli/common.py` — коннект, коды выхода,
  вывод, прогресс.
- **`config.py`** / **`credentials.py`** — TOML-конфиг с профилями (XDG-путь) и
  цепочка получения пароля.

## Ключевые инварианты (не сломать при правках)

- **Все IMAP-операции идут по UID** (стабильны в пределах UIDVALIDITY), не по
  порядковым номерам.
- **Чистка двухфазна.** `plan_cleanup` только строит план (ничего не удаляет);
  `apply_cleanup` требует `confirm=True`, сверяет UIDVALIDITY (иначе
  `UidValidityChanged`), помечает `\Deleted` по UID и делает UID EXPUNGE **с
  откатом** флагов при неудаче. Guardrails: `max_delete`, `expunge=False`.
- **migrate идемпотентен** — дедуп по `Message-ID`; сохраняет флаги (кроме
  `\Recent`) и `INTERNALDATE`. Повторный запуск безопасен.
- **Пароль никогда не принимается через argv.** Порядок: `password_command` →
  keyring → именованная env → `IMAP_KIT_PASSWORD` → inline из конфига → stdin →
  getpass. Данные в stdout, прогресс/ошибки в stderr; `--json` для агентов;
  фиксированные коды выхода (см. `cli/common.py` и `imap-kit describe`).

## Тесты

Contract-тесты гоняются через in-memory **`tests/fakes.py`** (`FakeBackend`) —
без реального сервера. Новую операцию сопровождать unit- и contract-тестами,
особенно проверки безопасности (подтверждение, откат, UIDVALIDITY, лимиты).

## Особенности окружения

- Локально может стоять другой Python — рабочий интерпретатор поднимается через
  `uv` (venv на 3.14). Всегда запускать инструменты через `uv run`.
- Проект **русскоязычный**: в ruff отключены RUF001/002/003 (кириллица не
  «неоднозначные символы»).
- Целевой Python 3.14: используется синтаксис PEP 758 (`except A, B:` без скобок)
  — это норма, не ошибка; так форматирует ruff.
- `prototype/` исключён из ruff/mypy; `*.csv`, `*.env`, `*.mbox` — в `.gitignore`
  (содержат адреса/секреты).
