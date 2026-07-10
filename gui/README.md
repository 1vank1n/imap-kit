# imap-kit GUI (Tauri 2 + Python-сайдкар)

Десктопная оболочка поверх того же ядра. Архитектура по
[исследованию](../docs/research/03-gui-stack.md): вся бизнес-логика остаётся на
Python, GUI её **не переписывает**, а общается с локальным сервисом.

```
┌────────────────────────┐        loopback HTTP (127.0.0.1, shared-токен)
│  Tauri 2 webview        │  ───────────────────────────────►  ┌───────────────────┐
│  (React / GUI-lite)     │  ◄───────────────────────────────  │ imap-kit serve    │
└────────────────────────┘                                     │ (FastAPI-сайдкар) │
        Rust-ядро Tauri запускает сайдкар как externalBin       │  → operations →   │
                                                                │    ImapBackend    │
                                                                └───────────────────┘
```

## Что уже готово (без Tauri)

`imap-kit serve` поднимает web-API + GUI-lite в браузере — работает уже сейчас:

```bash
pip install "imap-kit[gui]"
imap-kit serve                 # печатает URL с токеном, открой в браузере
```

Это тот же сервис, к которому будет ходить Tauri-webview.

## Что нужно доделать для нативного десктопа (требует Node + Rust)

Здесь — скаффолд-конфиги ([`src-tauri/tauri.conf.json`](src-tauri/tauri.conf.json),
[`package.json`](package.json)) как отправная точка. Сборка требует toolchain,
которого нет в CI этого репозитория, поэтому шаги оставлены владельцу:

1. Установить Node.js и Rust, `npm create tauri-app@latest` либо использовать
   эти конфиги.
2. Собрать standalone-сайдкар: `pyinstaller --onefile --name imap-kit ... `
   (см. [publish.yml](../.github/workflows/publish.yml)) и положить бинарник в
   `src-tauri/binaries/` как `externalBin`.
3. В Rust-`main` при старте запустить сайдкар (`tauri_plugin_shell`), получить
   `token`/`port` из его stdout и открыть окно на `http://127.0.0.1:PORT/?token=…`.
4. Фронт: можно взять готовый GUI-lite (`imap_kit/web/frontend.py`) или React-SPA
   в `dist/`.
5. Подпись/нотаризация вложенного сайдкара — см.
   [раздел 4 исследования](../docs/research/04-cross-platform-packaging.md).

Запасной вариант без второго языка — PySide6 (тоже поверх `imap_kit.operations`).
