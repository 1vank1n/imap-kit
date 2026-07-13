# Changelog

Все заметные изменения проекта документируются в этом файле.

Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/),
проект придерживается [Semantic Versioning](https://semver.org/lang/ru/).

## [Unreleased]

### Added
- Пакет `imap_kit` со слоистой архитектурой (`cli → operations → backends → ImapBackend`).
- Операции `migrate`, `audit`, `cleanup` (plan/apply), `size` — портированы из прототипа без потери поведения.
- Операция `backup` — экспорт папок в `.eml` + JSONL-сайдкар (инкрементально).
- Операция `import` — загрузка бэкапа обратно в ящик (дедуп по `Message-ID`).
- Операция `compare` — сверка двух ящиков по папкам.
- Единый CLI `imap-kit` на Typer; `describe` (реестр операций для агентов).
- Локальный web-GUI (`imap-kit serve`, extra `gui`) и Agent Skill `.claude/skills/imap-kit`.

[Unreleased]: https://github.com/1vank1n/imap-kit/commits/main
