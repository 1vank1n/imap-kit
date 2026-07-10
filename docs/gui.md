# GUI

imap-kit устроен так, что графический интерфейс не переписывает логику, а ходит в
локальный сервис поверх того же ядра (`imap_kit.operations`).

## Web-GUI (готово)

```bash
pip install "imap-kit[gui]"
imap-kit serve            # напечатает http://127.0.0.1:8765/?token=...
```

Откройте напечатанный URL в браузере. Сервис слушает только loopback
(`127.0.0.1`) и требует токен из URL — пароль остаётся в процессе `serve`, наружу
не уходит. Доступны размер, аудит, бэкап и двухфазная чистка (план → ввод
`DELETE` → применение).

Параметры: `--host`, `--port`, `--token`.

## Десктоп (Tauri) — скаффолд

Нативная оболочка (Tauri 2 + Python-сайдкар) вынесена в каталог `gui/` как
скаффолд: тот же web-сервис запускается как `externalBin`, а webview открывает
loopback-URL. Сборка требует Node + Rust — см. [gui/README](https://github.com/lukyanets/imap-kit/tree/main/gui)
и [раздел 3 исследования](https://github.com/lukyanets/imap-kit/blob/main/docs/research/03-gui-stack.md).
