"""Иерархия исключений imap-kit."""

from __future__ import annotations


class ImapKitError(Exception):
    """Базовый класс всех ошибок imap-kit."""


class BackendError(ImapKitError):
    """Сбой на стороне почтового бэкенда."""


class BackendConnectionError(BackendError):
    """Не удалось подключиться к серверу ящика."""


class AuthenticationError(BackendError):
    """Сервер отклонил учётные данные."""


class FolderError(BackendError):
    """Папку не удалось открыть или создать."""


class UidValidityChanged(BackendError):
    """UIDVALIDITY папки изменился — сохранённые UID устарели и небезопасны."""


class NotSupported(ImapKitError):
    """Бэкенд не поддерживает запрошенную возможность."""


class ConfigError(ImapKitError):
    """Некорректная или отсутствующая конфигурация."""


class CredentialsError(ImapKitError):
    """Не удалось получить пароль/секрет."""


class ConfirmationRequired(ImapKitError):
    """Деструктивная операция запрошена без явного подтверждения."""
