# Участие в разработке

Спасибо за интерес к imap-kit! Проект использует [uv](https://docs.astral.sh/uv/)
для управления окружением и сборкой.

## Быстрый старт

```bash
# установить нужный Python и синхронизировать dev-зависимости
uv python install 3.14
uv sync

# запустить CLI из исходников
uv run imap-kit --help

# тесты, линт, типы
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

## Правила

- **Ядро без сторонних зависимостей.** Модули `imap_kit.operations`,
  `imap_kit.backends`, `imap_kit.models` и т.д. импортируют только stdlib.
  Зависимости CLI (Typer/rich) и опциональные (keyring) живут в `imap_kit.cli`
  и за extras.
- **Безопасность прежде удобства.** Любая деструктивная операция — только через
  явный план + подтверждение. Секреты не логируем и не принимаем через argv.
- **Стиль:** Ruff (line-length 100) для линта и форматирования, mypy `strict`.
- **Коммиты:** [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`) — из них собирается
  CHANGELOG.
- Новые операции сопровождайте unit- и contract-тестами (через `FakeBackend`,
  без реального сервера).

## Прогон против реального IMAP

Для интеграционных проверок используйте одноразовый тестовый ящик, а не рабочий.
Никогда не коммитьте креды и CSV-отчёты.
