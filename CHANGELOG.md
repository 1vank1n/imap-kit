# Changelog

Все заметные изменения проекта документируются в этом файле.

Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/),
проект придерживается [Semantic Versioning](https://semver.org/lang/ru/).

## [Unreleased]

### Added
- Пакет `imap_kit` со слоистой архитектурой (`cli → operations → backends → ImapBackend`).
- Операции `migrate`, `audit`, `cleanup` (plan/apply), `size` — портированы из прототипа без потери поведения.
- Единый CLI `imap-kit` на Typer.

[Unreleased]: https://github.com/lukyanets/imap-kit/commits/main
