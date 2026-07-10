"""Modified UTF-7 (RFC 3501, §5.1.3) — кодирование имён IMAP-папок.

Единственная копия в проекте: в прототипе эти функции были продублированы в
каждом скрипте.
"""

from __future__ import annotations

import base64


def _b64encode(chunk: str) -> str:
    encoded = base64.b64encode(chunk.encode("utf-16-be")).rstrip(b"=")
    return encoded.replace(b"/", b",").decode("ascii")


def _b64decode(chunk: str) -> str:
    normalized = chunk.replace(",", "/")
    padded = normalized + "=" * (-len(normalized) % 4)
    return base64.b64decode(padded).decode("utf-16-be")


def encode(value: str) -> str:
    """Unicode-имя папки -> Modified UTF-7 (для отправки серверу)."""
    out: list[str] = []
    buffer = ""
    for char in value:
        if 0x20 <= ord(char) <= 0x7E:
            if buffer:
                out.append("&" + _b64encode(buffer) + "-")
                buffer = ""
            out.append("&-" if char == "&" else char)
        else:
            buffer += char
    if buffer:
        out.append("&" + _b64encode(buffer) + "-")
    return "".join(out)


def decode(value: str | bytes) -> str:
    """Modified UTF-7 -> Unicode-имя папки (для показа человеку)."""
    if isinstance(value, bytes):
        value = value.decode("ascii", "replace")
    out: list[str] = []
    idx = 0
    while idx < len(value):
        if value[idx] == "&":
            end = value.find("-", idx)
            if end == -1:
                end = len(value)
            chunk = value[idx + 1 : end]
            out.append("&" if chunk == "" else _b64decode(chunk))
            idx = end + 1
        else:
            out.append(value[idx])
            idx += 1
    return "".join(out)
