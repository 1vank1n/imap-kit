# Changelog

Все заметные изменения проекта документируются в этом файле.

Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/),
проект придерживается [Semantic Versioning](https://semver.org/lang/ru/).

## [0.2.0](https://github.com/1vank1n/imap-kit/compare/imap-kit-v0.1.0...imap-kit-v0.2.0) (2026-07-13)


### Features

* add agent skill, backup/export operation and recipes ([743cd97](https://github.com/1vank1n/imap-kit/commit/743cd97a0ec75026e8bb1018c5001db1a42f1650))
* add import and compare operations ([4b766ea](https://github.com/1vank1n/imap-kit/commit/4b766ea2727908f813b8c12b0ce7e669b3f2942a))
* add local web GUI sidecar and Tauri desktop scaffold ([e142e18](https://github.com/1vank1n/imap-kit/commit/e142e189838dc61ee7aa8b0f8134265f390b6666))
* add release automation, PyPI trusted publishing, binaries and docs ([5108a16](https://github.com/1vank1n/imap-kit/commit/5108a169ac2f8acad48ea786af5e1077cb34f168))
* consolidate prototype scripts into imap-kit library and CLI ([6cf9b11](https://github.com/1vank1n/imap-kit/commit/6cf9b11fac3c388323dce19d343c128a12c49c9e))


### Documentation

* set GitHub namespace to 1vank1n and refresh changelog ([90291b1](https://github.com/1vank1n/imap-kit/commit/90291b1af6633414c74ecbff74466e4071e947dd))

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
